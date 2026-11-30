#include "firmware_ota.h"
#include <stdbool.h>
#include <string.h>
#include "esp_app_desc.h"
#include "esp_app_format.h"
#include "esp_ota_ops.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "psa/crypto.h"
#include "network_link.h"

static atomic_bool can_ready, server_ready, pending;

void firmware_ota_can_ready(void) { atomic_store(&can_ready, true); }
void firmware_ota_server_ready(void) { atomic_store(&server_ready, true); }

static void boot_check(void *unused)
{
    for (unsigned i = 0; i < 300; ++i) {
        if (atomic_load(&can_ready) && atomic_load(&server_ready)) {
            if (esp_ota_mark_app_valid_cancel_rollback() == ESP_OK) {
                atomic_store(&pending, false);
                vTaskDelete(NULL);
                return;
            }
            break;
        }
        vTaskDelay(pdMS_TO_TICKS(100));
    }
    esp_ota_mark_app_invalid_rollback_and_reboot();
    esp_restart();
}

void firmware_ota_watch_boot(void)
{
    esp_ota_img_states_t state;
    if (esp_ota_get_state_partition(esp_ota_get_running_partition(), &state) == ESP_OK &&
        state == ESP_OTA_IMG_PENDING_VERIFY) {
        atomic_store(&pending, true);
        if (xTaskCreate(boot_check, "ota_check", 4096, NULL, 2, NULL) != pdPASS)
            esp_restart();
    }
}

typedef struct {
    esp_tls_t *tls;
    unsigned epoch;
    const atomic_uint *network_epoch;
    int64_t deadline;
} transfer_t;

static bool active(const transfer_t *t)
{
    return network_wifi_mode() && atomic_load(t->network_epoch) == t->epoch &&
           esp_timer_get_time() < t->deadline;
}

static bool read_exact(const transfer_t *t, uint8_t *out, size_t size)
{
    while (size && active(t)) {
        ssize_t n = esp_tls_conn_read(t->tls, out, size);
        if (n <= 0) return false;
        out += n;
        size -= n;
    }
    return size == 0 && active(t);
}

static bool send_bytes(esp_tls_t *tls, const void *data, size_t size)
{
    const uint8_t *p = data;
    while (size) {
        ssize_t n = esp_tls_conn_write(tls, p, size);
        if (n <= 0) return false;
        p += n;
        size -= n;
    }
    return true;
}

#define PREFIX_SIZE (sizeof(esp_image_header_t) + sizeof(esp_image_segment_header_t) + sizeof(esp_app_desc_t))

static bool compatible(const uint8_t *prefix)
{
    esp_image_header_t image;
    esp_app_desc_t desc;
    memcpy(&image, prefix, sizeof(image));
    memcpy(&desc, prefix + sizeof(image) + sizeof(esp_image_segment_header_t), sizeof(desc));
    return image.magic == ESP_IMAGE_HEADER_MAGIC && image.chip_id == CONFIG_IDF_FIRMWARE_CHIP_ID &&
           image.hash_appended && desc.magic_word == ESP_APP_DESC_MAGIC_WORD &&
           memcmp(desc.project_name, esp_app_get_description()->project_name, sizeof(desc.project_name)) == 0;
}

void firmware_ota_session(esp_tls_t *tls, unsigned epoch, const atomic_uint *network_epoch)
{
    transfer_t t = {tls, epoch, network_epoch, esp_timer_get_time() + 180000000};
    const esp_partition_t *slot = esp_ota_get_next_update_partition(NULL);
    if (!slot || atomic_load(&pending)) return;
    if (!send_bytes(tls, "OTA1", 4) ||
        !send_bytes(tls, esp_app_get_description()->app_elf_sha256, 32)) return;

    // A read-only post-reboot probe closes after reading the current build ID.
    uint8_t header[36], buf[2048];
    if (!read_exact(&t, header, sizeof(header))) return;
    uint32_t length;
    memcpy(&length, header, sizeof(length));  // wire length is little-endian on C5
    if (length < PREFIX_SIZE + 32 || length > slot->size ||
        !read_exact(&t, buf, PREFIX_SIZE) || !compatible(buf)) {
        send_bytes(tls, "FAIL", 4);
        return;
    }
    if (!active(&t)) return;
    esp_ota_handle_t handle = 0;
    psa_hash_operation_t hash = PSA_HASH_OPERATION_INIT;
    bool writing = false;
    if (psa_hash_setup(&hash, PSA_ALG_SHA_256) != PSA_SUCCESS ||
        esp_ota_begin(slot, OTA_WITH_SEQUENTIAL_WRITES, &handle) != ESP_OK) goto fail;
    writing = true;
    if (!send_bytes(tls, "SEND", 4)) goto fail;
    size_t n = PREFIX_SIZE;
    while (true) {
        if (psa_hash_update(&hash, buf, n) != PSA_SUCCESS ||
            esp_ota_write(handle, buf, n) != ESP_OK) goto fail;
        length -= n;
        if (!length) break;
        n = length < sizeof(buf) ? length : sizeof(buf);
        if (!read_exact(&t, buf, n)) goto fail;
    }
    if (psa_hash_verify(&hash, header + 4, 32) != PSA_SUCCESS) goto fail;
    writing = false;  // esp_ota_end frees the handle on either result
    if (esp_ota_end(handle) != ESP_OK || !send_bytes(tls, "GOOD", 4) ||
        !read_exact(&t, buf, 4) || memcmp(buf, "BOOT", 4) ||
        esp_ota_set_boot_partition(slot) != ESP_OK) goto fail;
    send_bytes(tls, "BOOT", 4);
    esp_restart();
    return;
fail:
    if (writing) esp_ota_abort(handle);
    psa_hash_abort(&hash);
    send_bytes(tls, "FAIL", 4);
}

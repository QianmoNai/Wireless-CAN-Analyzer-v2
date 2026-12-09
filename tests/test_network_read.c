#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../firmware/main/network_read.h"

/* Models NimBLE's ble_gatts_val_access(): offset 0 appends straight into the
 * response; a Read Blob appends into a temporary mbuf, then copies
 * [offset, end) into the response and ignores a failed copy. */
typedef struct {
    const char *value;          /* what network_config_read returns now */
    unsigned snapshots;
    char attr[NETWORK_READ_CAPACITY]; size_t attr_len;
    size_t append_budget;       /* bytes the attribute mbuf may still take */
    size_t free_bytes;          /* pool capacity seen by reserve and the copy */
    size_t reserved;            /* last reserve request */
} fake_t;

static size_t snapshot(void *context, char *out, size_t size)
{
    fake_t *f = context; size_t n = strlen(f->value);
    f->snapshots++;
    if (n >= size) return 0;
    memcpy(out, f->value, n); return n;
}
static bool append(void *context, const char *data, size_t size)
{
    fake_t *f = context;
    if (size > f->append_budget) return false;
    memcpy(f->attr, data, size); f->attr_len = size; return true;
}
static bool reserve(void *context, size_t bytes)
{
    fake_t *f = context; f->reserved = bytes; return bytes <= f->free_bytes;
}
static const network_read_ops_t ops = {snapshot, append, reserve};

/* One ATT request as the client sees it: status and delivered bytes. */
static int request(network_read_cache_t *c, fake_t *f, size_t offset, unsigned mtu, char *out, size_t *got)
{
    f->attr_len = 0;
    int rc = network_read_serve(c, offset, mtu, &ops, f);
    if (rc) return rc;
    if (offset > f->attr_len) return 0x07; /* BLE_ATT_ERR_INVALID_OFFSET */
    size_t n = f->attr_len - offset;
    if (n > mtu - 1) n = mtu - 1;
    if (offset && n > f->free_bytes) n = f->free_bytes; /* NimBLE's partial copy */
    memcpy(out, f->attr + offset, n); *got = n; return 0;
}
/* Client long read: Read, then Read Blob until a short response. */
static int long_read(network_read_cache_t *c, fake_t *f, unsigned mtu, char *out, size_t *len,
                     const char *change_after_first)
{
    size_t at = 0, got = 0; int rc;
    do {
        rc = request(c, f, at, mtu, out + at, &got);
        if (rc) return rc;
        at += got;
        if (change_after_first) { f->value = change_after_first; change_after_first = NULL; }
    } while (got == mtu - 1);
    *len = at; return 0;
}

int main(void)
{
    char a[333], b[333], out[1024]; size_t len;
    memset(a, 'a', 332); a[0] = '{'; a[331] = '}'; a[332] = 0;
    memset(b, 'b', 331); b[0] = '{'; b[330] = '}'; b[331] = 0;

    /* State changes between Read and Read Blob: still one consistent snapshot. */
    network_read_cache_t c = {0};
    fake_t f = {.value = a, .append_budget = 512, .free_bytes = 4096};
    assert(!long_read(&c, &f, 256, out, &len, b));
    assert(len == 332 && !memcmp(out, a, 332) && f.snapshots == 1);

    /* Only the window the response can carry is appended. */
    f.value = a; network_read_clear(&c);
    assert(!request(&c, &f, 0, 256, out, &len) && f.attr_len == 255);
    assert(!request(&c, &f, 255, 256, out, &len) && f.attr_len == 332 && len == 77);
    assert(f.reserved == 77 + NETWORK_READ_COPY_MARGIN);

    /* Pool cannot hold the Read Blob copy: explicit 0x11, never a short value. */
    f.free_bytes = 54; network_read_clear(&c);
    assert(long_read(&c, &f, 256, out, &len, NULL) == NETWORK_READ_NO_RESOURCES);
    /* Client retry after the pool recovers gets the full value. */
    f.free_bytes = 4096;
    assert(!long_read(&c, &f, 256, out, &len, NULL) && len == 332 && !memcmp(out, a, 332));

    /* Attribute append failure is reported, not truncated. */
    f.append_budget = 100; network_read_clear(&c);
    assert(request(&c, &f, 0, 256, out, &len) == NETWORK_READ_NO_RESOURCES);
    f.append_budget = 512;

    /* Short value fits one response: no Read Blob, no reserve needed. */
    f.value = "{\"busy\":false}"; f.reserved = 0; network_read_clear(&c);
    assert(!long_read(&c, &f, 247, out, &len, NULL) && len == 14 && f.reserved == 0);

    /* Exact multiple of MTU-1: final Read Blob returns 0 bytes successfully. */
    char e[247]; memset(e, 'e', 246); e[246] = 0; f.value = e; network_read_clear(&c);
    assert(!long_read(&c, &f, 124, out, &len, NULL) && len == 246);

    /* Read Blob without a prior Read generates a snapshot; offset past end is rejected. */
    f.value = a; network_read_clear(&c);
    assert(!request(&c, &f, 255, 256, out, &len) && len == 77);
    assert(request(&c, &f, 400, 256, out, &len) == 0x07);

    /* Empty snapshot and clear-on-write leave no data behind. */
    f.value = ""; network_read_clear(&c);
    assert(request(&c, &f, 0, 256, out, &len) == NETWORK_READ_NO_RESOURCES);
    f.value = a; assert(!request(&c, &f, 0, 256, out, &len));
    network_read_clear(&c);
    for (size_t i = 0; i < sizeof(c.data); i++) assert(!c.data[i]);
    assert(!c.len);
    puts("network read tests passed");
    return 0;
}

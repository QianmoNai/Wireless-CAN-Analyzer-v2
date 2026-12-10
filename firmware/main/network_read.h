#pragma once
#include <stdbool.h>
#include <stddef.h>

/* Long reads of the NETWORK characteristic (status JSON).
 *
 * NimBLE calls the access callback again for every ATT Read Blob and trims the
 * regenerated value to the requested offset. Two failure modes follow:
 *  1. busy/state can change between Read and Read Blob, stitching two
 *     different JSON snapshots together;
 *  2. ble_gatts_val_access() ignores the os_mbuf_appendfrom() result when it
 *     copies the Read Blob window into the response. Under mbuf pressure (radio
 *     activity such as an APPLY association) it then reports success with a short value and the
 *     client ends the long read with truncated JSON (e.g. 255 + 54 = 309 bytes).
 * Serve every Read Blob from the offset-0 snapshot, append only the window the
 * response can carry, and before handing a Read Blob back to NimBLE prove that
 * the copy it is about to make can be allocated; otherwise fail explicitly with
 * ATT 0x11 so the client retries instead of accepting a short response. */
enum { NETWORK_READ_CAPACITY = 512, NETWORK_READ_NO_RESOURCES = 0x11, NETWORK_READ_COPY_MARGIN = 128 };

typedef struct { char data[NETWORK_READ_CAPACITY]; size_t len; } network_read_cache_t;

typedef struct {
    size_t (*snapshot)(void *context, char *out, size_t size);
    /* Append to the attribute value mbuf; false when allocation failed. */
    bool (*append)(void *context, const char *data, size_t size);
    /* True when `bytes` can be allocated right now (probe, then free). */
    bool (*reserve)(void *context, size_t bytes);
} network_read_ops_t;

void network_read_clear(network_read_cache_t *cache);
/* Returns 0 or NETWORK_READ_NO_RESOURCES. */
int network_read_serve(network_read_cache_t *cache, size_t offset, unsigned mtu,
                       const network_read_ops_t *ops, void *context);

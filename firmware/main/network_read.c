#include "network_read.h"
#include <string.h>

void network_read_clear(network_read_cache_t *cache)
{
    /* The snapshot can hold the TLS token and fingerprint; never leave it. */
    memset(cache->data, 0, sizeof(cache->data));
    cache->len = 0;
}

int network_read_serve(network_read_cache_t *cache, size_t offset, unsigned mtu,
                       const network_read_ops_t *ops, void *context)
{
    if (offset == 0 || !cache->len) {
        network_read_clear(cache);
        size_t n = ops->snapshot(context, cache->data, sizeof(cache->data));
        cache->len = n < sizeof(cache->data) ? n : 0;
    }
    if (!cache->len) return NETWORK_READ_NO_RESOURCES;
    /* NimBLE sends at most ATT_MTU-1 bytes from offset and drops the rest. */
    size_t n = cache->len;
    if (mtu > 1 && offset + mtu - 1 < n) n = offset + mtu - 1;
    if (!ops->append(context, cache->data, n)) return NETWORK_READ_NO_RESOURCES;
    /* Read Blob: NimBLE copies [offset, n) into the response afterwards and
     * ignores a failed copy. Offsets past the end are rejected by NimBLE. */
    if (offset > 0 && offset < n && !ops->reserve(context, n - offset + NETWORK_READ_COPY_MARGIN))
        return NETWORK_READ_NO_RESOURCES;
    return 0;
}

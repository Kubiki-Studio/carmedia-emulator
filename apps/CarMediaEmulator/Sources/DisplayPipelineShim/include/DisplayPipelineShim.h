#ifndef DISPLAY_PIPELINE_SHIM_H
#define DISPLAY_PIPELINE_SHIM_H

#include <sys/types.h>

/// Non-variadic wrapper around shm_open(3), which Swift cannot call directly.
int cme_shm_open(const char *name, int oflag, mode_t mode);

#endif

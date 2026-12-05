/* SPDX-License-Identifier: GPL-2.0-or-later
 * Atlas's fault-tolerant reads of the game's memory: a stale or freed pointer in the game's
 * structures gives a failed read instead of a crash. Windows: ReadProcessMemory on the own
 * process. Linux: process_vm_readv on the own process (no ptrace permission is involved for
 * the calling process itself); an unmapped or unreadable page fails with EFAULT.
 */
#ifndef RUNTIME_SAFE_READ_H
#define RUNTIME_SAFE_READ_H

#include <stddef.h>
#include <stdint.h>

#ifdef _WIN32
#include <windows.h>
#else
#include <sys/types.h>
#include <sys/uio.h>
#include <unistd.h>
#endif

/* 1 when all `size` bytes at `at` were copied to `out`, 0 otherwise (nothing is trusted then). */
static inline int runtime_safe_read(uintptr_t at, void *out, size_t size) {
    if (!at || at < 0x10000 || !out || !size) return 0;
#ifdef _WIN32
    SIZE_T done = 0;
    return ReadProcessMemory(GetCurrentProcess(), (const void *)at, out, size, &done) && done == size;
#else
    struct iovec local = {out, size};
    struct iovec remote = {(void *)at, size};
    return process_vm_readv(getpid(), &local, 1, &remote, 1, 0) == (ssize_t)size;
#endif
}

#endif

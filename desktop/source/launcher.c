#define UNICODE
#define _UNICODE
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wchar.h>

#define CAPACITY 32768

static int is_file(const wchar_t *path) {
    DWORD attrs = GetFileAttributesW(path);
    return attrs != INVALID_FILE_ATTRIBUTES && !(attrs & FILE_ATTRIBUTE_DIRECTORY);
}

/* The only launch target is the adjacent bundled Python and app/start.py.
   No shell, installer, elevation or arguments from the caller. */
int WINAPI WinMain(HINSTANCE h, HINSTANCE prev, LPSTR cmd, int show) {
    static wchar_t dir[CAPACITY], exe[CAPACITY], script[CAPACITY], args[CAPACITY];
    STARTUPINFOW si = {0};
    PROCESS_INFORMATION pi = {0};
    DWORD rc = 1;
    DWORD n = GetModuleFileNameW(NULL, dir, CAPACITY);
    if (!n || n >= CAPACITY) goto error;
    wchar_t *separator = wcsrchr(dir, L'\\');
    if (!separator) goto error;
    separator[1] = 0;  /* Keep the slash, including when launched from a drive root. */
    int a = swprintf(exe, CAPACITY, L"%lsruntime\\pythonw.exe", dir);
    int b = swprintf(script, CAPACITY, L"%lsapp\\start.py", dir);
    if (a <= 0 || a >= CAPACITY || b <= 0 || b >= CAPACITY) goto error;
    if (!is_file(exe) || !is_file(script)) goto error;
    int len = swprintf(args, CAPACITY, L"\"%ls\" -I -S -B -X utf8 \"%ls\"", exe, script);
    if (len <= 0 || len >= CAPACITY) goto error;

    si.cb = sizeof(si);
    if (!CreateProcessW(exe, args, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi)) goto error;
    CloseHandle(pi.hThread);
    if (WaitForSingleObject(pi.hProcess, INFINITE) == WAIT_OBJECT_0)
        GetExitCodeProcess(pi.hProcess, &rc);
    CloseHandle(pi.hProcess);
    if (rc && rc != 2)
        MessageBoxW(NULL, L"Rook stopped unexpectedly. See START HERE.txt for diagnostic steps.",
                    L"Rook", MB_OK | MB_ICONERROR);
    return (int)rc;

error:
    MessageBoxW(NULL, L"Rook could not open its bundled files. Use Extract All to unpack the entire "
                       L"ZIP into a short local folder. Keep app and runtime beside Rook.exe, "
                       L"then open Rook.exe from that folder.", L"Rook", MB_OK | MB_ICONERROR);
    return 1;
}

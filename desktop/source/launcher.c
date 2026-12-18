#define UNICODE
#define _UNICODE
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wchar.h>

/* A fixed-path launcher. No shell, installer, elevation or command line passthrough. */
int WINAPI WinMain(HINSTANCE h, HINSTANCE prev, LPSTR cmd, int show) {
    static wchar_t dir[32768], exe[32768], script[32768], args[32768];
    DWORD n=GetModuleFileNameW(NULL, dir, 32768);
    if(!n || n>16000 || !wcsrchr(dir, L'\\')) goto error;
    *wcsrchr(dir,L'\\')=0;
    swprintf(exe,32768,L"%ls\\runtime\\pythonw.exe",dir);
    swprintf(script,32768,L"%ls\\app\\start.py",dir);
    swprintf(args,32768,L"\"%ls\" -I -S -B -X utf8 \"%ls\"",exe,script);
    if(GetFileAttributesW(script)==INVALID_FILE_ATTRIBUTES) goto error;
    STARTUPINFOW si={0}; si.cb=sizeof(si);
    PROCESS_INFORMATION pi={0};
    if(!CreateProcessW(exe,args,NULL,NULL,FALSE,0,NULL,dir,&si,&pi)) goto error;
    CloseHandle(pi.hThread);
    WaitForSingleObject(pi.hProcess,INFINITE);
    DWORD rc=0;
    GetExitCodeProcess(pi.hProcess,&rc);
    CloseHandle(pi.hProcess);
    if(rc && rc!=2)
        MessageBoxW(NULL,L"TraceWorks stopped unexpectedly. Extract the whole ZIP and run Scout again. See START HERE.txt for the diagnostic steps.",L"TraceWorks",MB_OK|MB_ICONERROR);
    return rc;
error:
    MessageBoxW(NULL,L"TraceWorks needs the app and runtime folders beside it. Use Extract All on the ZIP, then open TraceWorks.exe in the extracted folder.",L"TraceWorks",MB_OK|MB_ICONERROR);
    return 1;
}

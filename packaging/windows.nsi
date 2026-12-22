Unicode true
RequestExecutionLevel user
!include "x64.nsh"
!define APP "Steam Recording Studio"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\SteamRecordingStudio"
Name "${APP}"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\SteamRecordingStudio"
Icon "${PAYLOAD}\studio.ico"
UninstallIcon "${PAYLOAD}\studio.ico"
SetCompressor /SOLID lzma
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "${APP}"
VIAddVersionKey "FileDescription" "${APP} Installer"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "Steam Recording Studio contributors"
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "This build requires 64-bit Windows."
    Abort
  ${EndIf}
FunctionEnd

Section
  SetShellVarContext current
  SetOutPath "$INSTDIR\app"
  File /r "${PAYLOAD}\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$SMPROGRAMS\${APP}.lnk" "$INSTDIR\app\pythonw.exe" "-B -m steam_saver" "$INSTDIR\app\studio.ico"
  WriteRegStr HKCU "${KEY}" "DisplayName" "${APP}"
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\app\studio.ico"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
SectionEnd

Function .onInstSuccess
  IfSilent done
  Exec '"$INSTDIR\app\pythonw.exe" -B -m steam_saver'
  done:
FunctionEnd

Section "Uninstall"
  SetShellVarContext current
  ReadRegStr $0 HKCU "${KEY}" "InstallLocation"
  StrCmp $0 "$INSTDIR" +2
    Abort
  IfFileExists "$INSTDIR\app\steam_saver\__main__.py" +2
    Abort
  IfFileExists "$INSTDIR\app\python313.dll" 0 stopped
  ClearErrors
  FileOpen $1 "$INSTDIR\app\python313.dll" a
  IfErrors inuse
  FileClose $1
  Goto stopped
  inuse:
    MessageBox MB_ICONSTOP "Close Steam Recording Studio before uninstalling." /SD IDOK
    Abort
  stopped:
  SetOutPath "$TEMP"
  Delete "$SMPROGRAMS\${APP}.lnk"
  DeleteRegKey HKCU "${KEY}"
  RMDir /r "$INSTDIR\app"
  RMDir /r "$LOCALAPPDATA\steam-recording-studio\media-tools\1.1.0"
  RMDir "$LOCALAPPDATA\steam-recording-studio\media-tools"
  RMDir "$LOCALAPPDATA\steam-recording-studio"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd

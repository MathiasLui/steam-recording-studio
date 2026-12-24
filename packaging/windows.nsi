Unicode true
RequestExecutionLevel user
!include "x64.nsh"
!include "FileFunc.nsh"
!define APP "Steam Recording Studio"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\SteamRecordingStudio"
!define TOOLS "media-tools\1.1.0"
Name "${APP}"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\SteamRecordingStudio"
InstallDirRegKey HKCU "${KEY}" "InstallLocation"
Icon "${PAYLOAD}\studio.ico"
UninstallIcon "${PAYLOAD}\studio.ico"
SetCompressor /SOLID lzma
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "${APP}"
VIAddVersionKey "FileDescription" "${APP} Installer"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "Steam Recording Studio contributors"
Page directory "" "" CheckLocation
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles

Var previous
Var toolsSource

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "This build requires 64-bit Windows."
    Abort
  ${EndIf}
  ReadRegStr $previous HKCU "${KEY}" "InstallLocation"
  StrCmp $previous "" done
  IfFileExists "$previous\Uninstall.exe" 0 missing
  IfFileExists "$previous\app\steam_saver\__main__.py" 0 missing
  IfFileExists "$previous\app\python313.dll" 0 missing
  StrCpy $toolsSource "$previous\media-tools"
  IfFileExists "$toolsSource\1.1.0\ffmpeg.exe" done
  ; v0.6.0 and older stored the optional tools separately.
  IfFileExists "$previous\app\studio.install" done
  StrCpy $toolsSource "$LOCALAPPDATA\steam-recording-studio\media-tools"
  Goto done
  missing:
    StrCpy $previous ""
  done:
FunctionEnd

Function CheckLocation
  ; Never adopt another program's files, or nest a new install in a
  ; directory that will be retired after the move.
  StrCmp $INSTDIR $previous valid
  IfFileExists "$INSTDIR\app" conflict
  IfFileExists "$INSTDIR\Uninstall.exe" conflict
  IfFileExists "$INSTDIR\media-tools" conflict
  StrCpy $0 "$INSTDIR"
  parent:
    StrCmp $0 "$previous\app" conflict
    StrCmp $0 "$previous\media-tools" conflict
    ${GetParent} "$0" $1
    StrCmp $1 "" valid
    StrCmp $1 $0 conflict
    StrCpy $0 "$1"
    Goto parent
  conflict:
    MessageBox MB_ICONSTOP "Choose a separate installation folder without existing app, media-tools or Uninstall.exe files." /SD IDOK
    Abort
  valid:
FunctionEnd

!macro RemoveTools DIR
  Delete "${DIR}\1.1.0\ffmpeg.exe"
  Delete "${DIR}\1.1.0\ffprobe.exe"
  Delete "${DIR}\1.1.0\LICENSE"
  Delete "${DIR}\1.1.0\README.txt"
  Delete "${DIR}\1.1.0\GPLv3.txt"
  RMDir "${DIR}\1.1.0"
  RMDir "${DIR}"
!macroend

Section
  SetShellVarContext current
  Call CheckLocation
  StrCmp $previous "" extract
  ClearErrors
  FileOpen $1 "$previous\app\python313.dll" a
  IfErrors inuse
  FileClose $1
  extract:
  ClearErrors
  SetOutPath "$INSTDIR\app"
  IfErrors writeFailed
  File /r "${PAYLOAD}\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  IfErrors writeFailed

  ; Preserve a private download across upgrades, including a change of drive.
  StrCmp $toolsSource "" register
  StrCmp $toolsSource "$INSTDIR\media-tools" register
  IfFileExists "$toolsSource\1.1.0\ffmpeg.exe" 0 register
  IfFileExists "$toolsSource\1.1.0\ffprobe.exe" 0 register
  ClearErrors
  CreateDirectory "$INSTDIR\media-tools"
  Rename "$toolsSource\1.1.0" "$INSTDIR\${TOOLS}"
  IfErrors 0 migrated
  ClearErrors
  CreateDirectory "$INSTDIR\${TOOLS}"
  CopyFiles /SILENT /FILESONLY "$toolsSource\1.1.0\*.*" "$INSTDIR\${TOOLS}"
  IfErrors migrationFailed
  IfFileExists "$INSTDIR\${TOOLS}\ffmpeg.exe" 0 migrationFailed
  IfFileExists "$INSTDIR\${TOOLS}\ffprobe.exe" 0 migrationFailed
  !insertmacro RemoveTools "$toolsSource"
  migrated:
  RMDir "$toolsSource"
  RMDir "$LOCALAPPDATA\steam-recording-studio"

  register:
  ClearErrors
  CreateShortcut "$SMPROGRAMS\${APP}.lnk" "$INSTDIR\app\pythonw.exe" "-B -m steam_saver" "$INSTDIR\app\studio.ico"
  WriteRegStr HKCU "${KEY}" "DisplayName" "${APP}"
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\app\studio.ico"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
  IfErrors writeFailed
  StrCmp $previous "" done
  StrCmp $previous $INSTDIR done
  Delete "$previous\Uninstall.exe"
  RMDir /r "$previous\app"
  RMDir "$previous"
  Goto done
  writeFailed:
    MessageBox MB_ICONSTOP "Could not finish installing. Check free space and write permissions." /SD IDOK
    Abort
  inuse:
    MessageBox MB_ICONSTOP "Close Steam Recording Studio before upgrading." /SD IDOK
    Abort
  migrationFailed:
    MessageBox MB_ICONSTOP "Could not move FFmpeg. Check free space and write permissions." /SD IDOK
    Abort
  done:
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
  !insertmacro RemoveTools "$INSTDIR\media-tools"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd

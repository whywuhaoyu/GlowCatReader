Unicode true
RequestExecutionLevel user
ManifestDPIAware true
!include "MUI2.nsh"
!include "x64.nsh"
!include "FileFunc.nsh"
!include "Win\COM.nsh"

Name "光猫阅读"
OutFile "${OUTPUT}"
InstallDir ""
Var UpgradeDir
Icon "..\desktop\icons\icon.ico"
SetCompressor /SOLID lzma
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "光猫阅读"
VIAddVersionKey "FileDescription" "光猫阅读 Windows x64 安装程序"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "GlowCat Reader · MIT"

!define MUI_PAGE_CUSTOMFUNCTION_SHOW ShowUpgradeDirectory
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_LANGUAGE "SimpChinese"

Function DetectInstalledReader
  StrCpy $R0 "$SMPROGRAMS\光猫阅读.lnk"
  ${IfNot} ${FileExists} "$R0"
    StrCpy $R0 "$APPDATA\Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar\光猫阅读.lnk"
    IfFileExists "$R0" 0 done
  ${EndIf}
  !insertmacro ComHlpr_CreateInProcInstance ${CLSID_ShellLink} ${IID_IShellLink} r0 ""
  ${If} $0 P= 0
    Goto invalidLink
  ${EndIf}
  ${IUnknown::QueryInterface} $0 '("${IID_IPersistFile}",.r1)'
  ${If} $1 P= 0
    ${IUnknown::Release} $0 ""
    Goto invalidLink
  ${EndIf}
  ${IPersistFile::Load} $1 '(R0,0).r2'
  ${IUnknown::Release} $1 ""
  ${If} $2 = 0
    ${IShellLink::GetPath} $0 '(.r3,${NSIS_MAX_STRLEN},0,0).r2'
  ${EndIf}
  ${IUnknown::Release} $0 ""
  ${If} $2 != 0
    Goto invalidLink
  ${EndIf}
  ${GetParent} "$3" $5
  ${If} $3 != "$5\GlowCatReader.exe"
    Goto invalidLink
  ${EndIf}
  StrCpy $4 $3 3
  System::Call 'kernel32::GetDriveTypeW(w r4)i.r6'
  StrLen $7 "$5"
  ${If} $6 != 3
  ${OrIf} $7 <= 3
    Goto badLocation
  ${EndIf}
  ${IfNot} ${FileExists} "$5\.glowcat-upgrade-v1\switching"
  ${AndIfNot} ${FileExists} "$3"
    Goto badLocation
  ${EndIf}
  ${IfNot} ${FileExists} "$5\.glowcat-upgrade-v1\switching"
  ${AndIfNot} ${FileExists} "$5\backend\glowcatreader-server.exe"
    badLocation:
    MessageBox MB_OK|MB_ICONSTOP "原安装目录不可用或不完整，请检查光猫阅读快捷方式及安装文件。$\r$\n$5" /SD IDOK
    Abort
  ${EndIf}
  StrCpy $UpgradeDir "$5"
  Return
  invalidLink:
    MessageBox MB_OK|MB_ICONSTOP "无法从“光猫阅读”快捷方式确认原安装目录，请检查快捷方式后再安装。$\r$\n$R0" /SD IDOK
    Abort
  done:
FunctionEnd

Function ShowUpgradeDirectory
  ${If} $UpgradeDir != ""
    SendMessage $mui.DirectoryPage.Text ${WM_SETTEXT} 0 "STR:已找到光猫阅读。点击“安装”会在原目录更新，保留现有快捷方式和用户数据。"
    SendMessage $mui.DirectoryPage.Directory ${EM_SETREADONLY} 1 0
    EnableWindow $mui.DirectoryPage.BrowseButton 0
  ${EndIf}
FunctionEnd

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_OK|MB_ICONSTOP "需要 64 位 Windows。" /SD IDOK
    Abort
  ${EndIf}
  FindWindow $0 "io.github.whywuhaoyu.inkdesk-sic"
  ${If} $0 != 0
    MessageBox MB_OK|MB_ICONSTOP "请先退出光猫阅读，再运行安装程序。" /SD IDOK
    Abort
  ${EndIf}
  SetShellVarContext current
  ; 显式 /D= 保留原语义。正常升级沿用开始菜单指向的安装目录，保持任务栏标识稳定。
  ${If} $INSTDIR == ""
    Call DetectInstalledReader
    ${If} $UpgradeDir != ""
      StrCpy $INSTDIR "$UpgradeDir"
    ${Else}
      StrCpy $INSTDIR "$LOCALAPPDATA\Programs\GlowCatReader"
    ${EndIf}
  ${EndIf}
FunctionEnd

Section "光猫阅读"
  ; 解压未完成时不接触安装目录。应用入口最后发布，失败由同卷暂存记录回滚。
  InitPluginsDir
  ClearErrors
  SetOutPath "$PLUGINSDIR\payload"
  SetOverwrite on
  File /r "${PAYLOAD}\*"
  IfErrors failed
  SetOutPath "$PLUGINSDIR"
  File /oname=glowcat-install.exe "${INSTALL_HELPER}"
  IfErrors failed
  ExecWait '"$PLUGINSDIR\glowcat-install.exe" "$INSTDIR\."' $0
  IfErrors failed
  StrCmp $0 0 installed
  failed:
    SetErrorLevel 2
    MessageBox MB_OK|MB_ICONSTOP "未完成安装。请检查光猫阅读是否已退出、目录是否为原安装目录、空间和写入权限是否足够。$\r$\n如曾中断，请使用同一安装包在原目录重新运行，以恢复并完成更新。" /SD IDOK
    Abort
  installed:
    SetOutPath "$INSTDIR"
    IfSilent done
    ${If} $UpgradeDir != ""
      IfFileExists "$SMPROGRAMS\光猫阅读.lnk" done
    ${EndIf}
    CreateShortcut "$SMPROGRAMS\光猫阅读.lnk" "$INSTDIR\GlowCatReader.exe" "" "$INSTDIR\GlowCatReader.exe"
  done:
SectionEnd

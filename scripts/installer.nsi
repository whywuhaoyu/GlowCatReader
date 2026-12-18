Unicode true
RequestExecutionLevel user
ManifestDPIAware true
!include "MUI2.nsh"
!include "x64.nsh"

Name "光猫阅读"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\GlowCatReader"
Icon "..\desktop\icons\icon.ico"
SetCompressor /SOLID lzma
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "光猫阅读"
VIAddVersionKey "FileDescription" "光猫阅读 Windows x64 安装程序"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "GlowCat Reader · MIT"

!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_LANGUAGE "SimpChinese"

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
FunctionEnd

Section "光猫阅读"
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  IfFileExists "$INSTDIR\GlowCatReader.exe" existing fresh
  existing:
    IfFileExists "$INSTDIR\backend\glowcatreader-server.exe" install conflict
  fresh:
    IfFileExists "$INSTDIR\backend\*.*" conflict
    IfFileExists "$INSTDIR\third-party\*.*" conflict
    IfFileExists "$INSTDIR\LICENSE" conflict install
  conflict:
    MessageBox MB_OK|MB_ICONSTOP "目录中已有其他程序或同名文件，请选择独立的光猫阅读目录。" /SD IDOK
    Abort
  install:
    SetOverwrite on
    File /r "${PAYLOAD}\*"
    IfSilent done
    CreateShortcut "$SMPROGRAMS\光猫阅读.lnk" "$INSTDIR\GlowCatReader.exe" "" "$INSTDIR\GlowCatReader.exe"
  done:
SectionEnd

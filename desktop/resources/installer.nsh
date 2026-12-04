# What the installer shows while it works: the list of steps, one line per phase.
# The stock template hides the list and prints nothing; its checks and its order of work stay as they are.

# The template leaves these two to a script that defines customCheckAppRunning.
!include "getProcessInfo.nsh"
Var pid

# The page of the install: 1016 is the list of lines, 1027 the "Show details" button.
!macro phaseList
  ${IfNot} ${Silent}
    SetDetailsPrint both
    FindWindow $R9 "#32770" "" $HWNDPARENT
    GetDlgItem $R8 $R9 1016
    ShowWindow $R8 5
    GetDlgItem $R8 $R9 1027
    ShowWindow $R8 0
  ${EndIf}
!macroend

# One line: Simplified Chinese for language 2052, English otherwise.
!macro phase zh en
  ${If} $LANGUAGE == 2052
    DetailPrint "${zh}"
  ${Else}
    DetailPrint "${en}"
  ${EndIf}
!macroend

# First step of the install and of the uninstall: the template's own check for a running app.
!macro customCheckAppRunning
  !insertmacro phaseList
  !insertmacro phase "正在检查 ${PRODUCT_NAME} 是否在运行…" "Checking whether ${PRODUCT_NAME} is running..."
  !insertmacro IS_POWERSHELL_AVAILABLE
  !insertmacro _CHECK_APP_RUNNING
!ifndef BUILD_UNINSTALLER
  # Next, in the template: the previous version is removed, the files are unpacked and copied.
  !insertmacro phase "正在移除旧版本并解压程序文件（几百 MB，需要一到两分钟）…" "Removing the previous version and unpacking the program files (a few hundred MB, one to two minutes)..."
!endif
!macroend

!ifndef BUILD_UNINSTALLER
# The files are in place; next: the uninstaller, the registry entries, the shortcuts.
!macro customFiles_x64
  !insertmacro phase "正在创建卸载程序和快捷方式…" "Creating the uninstaller and the shortcuts..."
!macroend

!macro customInstall
  !insertmacro phase "安装完成。首次启动会准备运行环境，需要十几秒。" "Installed. The first start prepares the runtime, which takes some ten seconds."
!macroend
!endif

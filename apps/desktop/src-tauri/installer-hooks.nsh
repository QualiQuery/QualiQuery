; Retire only the obsolete paths packaged in the v0.1.4 NSIS installer
; (SHA256 c5259d628657b4e70b4b09ea01f96040d28434f37bca78811d7f811c4f9fbfe2).
; The updater skips the old uninstaller. Never recursively remove an install tree.
Var QQPreviousDirectory

!macro NSIS_HOOK_PREINSTALL
  ReadRegStr $QQPreviousDirectory SHCTX "${MANUPRODUCTKEY}" ""
!macroend

!macro NSIS_HOOK_POSTINSTALL
  ; The default NSIS template ignores failed WriteRegStr calls. Never report
  ; success (or launch via /R) when Windows cannot locate this installation.
  Push $0
  ReadRegStr $0 SHCTX "${MANUPRODUCTKEY}" ""
  StrCmp $0 "$INSTDIR" 0 qq_registration_failed
  ReadRegStr $0 SHCTX "${UNINSTKEY}" "InstallLocation"
  StrCmp $0 "$\"$INSTDIR$\"" 0 qq_registration_failed
  ReadRegStr $0 SHCTX "${UNINSTKEY}" "DisplayVersion"
  StrCmp $0 "${VERSION}" 0 qq_registration_failed
  ReadRegStr $0 SHCTX "${UNINSTKEY}" "UninstallString"
  StrCmp $0 "$\"$INSTDIR\uninstall.exe$\"" 0 qq_registration_failed
  IfFileExists "$INSTDIR\uninstall.exe" qq_registration_ok
qq_registration_failed:
  Pop $0
  MessageBox MB_OK|MB_ICONSTOP "Windows 未能登记安装信息。请检查当前用户的写入权限后重试。$\r$\nWindows could not register QualiQuery. Check write access for this user and retry." /SD IDOK
  SetErrorLevel 1
  Abort
qq_registration_ok:
  Pop $0
  StrCmp $QQPreviousDirectory "$INSTDIR" 0 qq_cleanup_done
  IfFileExists "$INSTDIR\_up_\web-dist\index.html" 0 qq_cleanup_done
  Push $0
  ; Do not follow junctions or symbolic links into unrelated directories.
  System::Call 'kernel32::GetFileAttributesW(w "$INSTDIR") i .r0'
  IntOp $0 $0 & 0x400
  IntCmp $0 0 +2
  Goto qq_cleanup_end
  System::Call 'kernel32::GetFileAttributesW(w "$INSTDIR\_up_") i .r0'
  IntOp $0 $0 & 0x400
  IntCmp $0 0 +2
  Goto qq_cleanup_end
  System::Call 'kernel32::GetFileAttributesW(w "$INSTDIR\_up_\web-dist") i .r0'
  IntOp $0 $0 & 0x400
  IntCmp $0 0 +2
  Goto qq_cleanup_end
  System::Call 'kernel32::GetFileAttributesW(w "$INSTDIR\_up_\web-dist\assets") i .r0'
  IntOp $0 $0 & 0x400
  IntCmp $0 0 +2
  Goto qq_cleanup_end
  System::Call 'kernel32::GetFileAttributesW(w "$INSTDIR\_up_\web-dist\brand") i .r0'
  IntOp $0 $0 & 0x400
  IntCmp $0 0 +2
  Goto qq_cleanup_end
  Delete "$INSTDIR\_up_\web-dist\assets\Alert-BVR42aDL.js"
  Delete "$INSTDIR\_up_\web-dist\assets\AlertCircleOutline-CeE6cd0h.js"
  Delete "$INSTDIR\_up_\web-dist\assets\ArrowBackOutline-C1JfPubF.js"
  Delete "$INSTDIR\_up_\web-dist\assets\ArrowForwardOutline-KNbP79Lr.js"
  Delete "$INSTDIR\_up_\web-dist\assets\CategoryTag.vue_vue_type_script_setup_true_lang-a8eXsgcW.js"
  Delete "$INSTDIR\_up_\web-dist\assets\CheckboxGroup-BPE9hoJF.js"
  Delete "$INSTDIR\_up_\web-dist\assets\ChevronDownOutline-ZbA_fw5v.js"
  Delete "$INSTDIR\_up_\web-dist\assets\ChevronForwardOutline-B1KHf2HO.js"
  Delete "$INSTDIR\_up_\web-dist\assets\ChevronLeft-BzthERgf.js"
  Delete "$INSTDIR\_up_\web-dist\assets\ChevronRight-BYmqFblQ.js"
  Delete "$INSTDIR\_up_\web-dist\assets\DataTable-YM5vtrij.js"
  Delete "$INSTDIR\_up_\web-dist\assets\DefaultLayout-C8gbS0wz.css"
  Delete "$INSTDIR\_up_\web-dist\assets\DefaultLayout-D8pWDZ1q.js"
  Delete "$INSTDIR\_up_\web-dist\assets\DrawerContent-BsLfkV9L.js"
  Delete "$INSTDIR\_up_\web-dist\assets\Dropdown-BaT6sVZ5.js"
  Delete "$INSTDIR\_up_\web-dist\assets\Ellipsis-4-c6l15Y.js"
  Delete "$INSTDIR\_up_\web-dist\assets\EmptyState-DOy0Elhy.js"
  Delete "$INSTDIR\_up_\web-dist\assets\EmptyState-DalqHE0T.css"
  Delete "$INSTDIR\_up_\web-dist\assets\EntityDetailView-20IxO0aW.css"
  Delete "$INSTDIR\_up_\web-dist\assets\EntityDetailView-QwLTrtR8.js"
  Delete "$INSTDIR\_up_\web-dist\assets\EntityPage-CVE1MZVB.css"
  Delete "$INSTDIR\_up_\web-dist\assets\EntityPage-DlfLt2Ld.js"
  Delete "$INSTDIR\_up_\web-dist\assets\EvidenceDrawer-COPctVWh.js"
  Delete "$INSTDIR\_up_\web-dist\assets\EvidenceDrawer-DnJeIRBG.css"
  Delete "$INSTDIR\_up_\web-dist\assets\HistoryPage-B3kip7ZR.css"
  Delete "$INSTDIR\_up_\web-dist\assets\HistoryPage-CXuMAL3W.js"
  Delete "$INSTDIR\_up_\web-dist\assets\Input-BE4UUGI4.js"
  Delete "$INSTDIR\_up_\web-dist\assets\JobsPage-Bgga6VRz.js"
  Delete "$INSTDIR\_up_\web-dist\assets\JobsPage-CVn8J6fH.css"
  Delete "$INSTDIR\_up_\web-dist\assets\JsonBlock-CWlAJ0yn.css"
  Delete "$INSTDIR\_up_\web-dist\assets\JsonBlock-CWnjCVqA.js"
  Delete "$INSTDIR\_up_\web-dist\assets\LayersOutline-CjFQ_pqN.js"
  Delete "$INSTDIR\_up_\web-dist\assets\ListOutline-Du6FBVZi.js"
  Delete "$INSTDIR\_up_\web-dist\assets\LoginPage-41l8HEqY.css"
  Delete "$INSTDIR\_up_\web-dist\assets\LoginPage-Bmkh90Bm.js"
  Delete "$INSTDIR\_up_\web-dist\assets\NotFoundPage-CqqZgwaj.js"
  Delete "$INSTDIR\_up_\web-dist\assets\PageHeader-BjdRnpot.css"
  Delete "$INSTDIR\_up_\web-dist\assets\PageHeader-CFGv6KR7.js"
  Delete "$INSTDIR\_up_\web-dist\assets\Popover-CWg0xM3u.js"
  Delete "$INSTDIR\_up_\web-dist\assets\Progress-BYJOrDd3.js"
  Delete "$INSTDIR\_up_\web-dist\assets\PulseOutline-Sh0iJS9E.js"
  Delete "$INSTDIR\_up_\web-dist\assets\QueryPage-IMFA6LQb.css"
  Delete "$INSTDIR\_up_\web-dist\assets\QueryPage-QTTJ7iAI.js"
  Delete "$INSTDIR\_up_\web-dist\assets\QuickHomePage-BH7kFdrq.css"
  Delete "$INSTDIR\_up_\web-dist\assets\QuickHomePage-D6a4JYNz.js"
  Delete "$INSTDIR\_up_\web-dist\assets\QuickQueryPage-C0kuWC8u.css"
  Delete "$INSTDIR\_up_\web-dist\assets\QuickQueryPage-XKhfe2Ye.js"
  Delete "$INSTDIR\_up_\web-dist\assets\RadioButton-BA24G8Ge.js"
  Delete "$INSTDIR\_up_\web-dist\assets\RadioGroup-BGUAl4i2.js"
  Delete "$INSTDIR\_up_\web-dist\assets\RecordFields-C8I9tRuf.css"
  Delete "$INSTDIR\_up_\web-dist\assets\RecordFields-CAMSaDUL.js"
  Delete "$INSTDIR\_up_\web-dist\assets\RefreshOutline-CiiyCpCT.js"
  Delete "$INSTDIR\_up_\web-dist\assets\ResultTable-CQw46XD9.css"
  Delete "$INSTDIR\_up_\web-dist\assets\ResultTable-ClVYfSBE.js"
  Delete "$INSTDIR\_up_\web-dist\assets\SearchOutline-DllTFwYB.js"
  Delete "$INSTDIR\_up_\web-dist\assets\Select-BR7JQiMy.js"
  Delete "$INSTDIR\_up_\web-dist\assets\SettingsPage-3M7djZXk.css"
  Delete "$INSTDIR\_up_\web-dist\assets\SettingsPage-DzDNNK1j.js"
  Delete "$INSTDIR\_up_\web-dist\assets\Skeleton-BAvYlno2.js"
  Delete "$INSTDIR\_up_\web-dist\assets\SourcesPage-ClIk0BLW.css"
  Delete "$INSTDIR\_up_\web-dist\assets\SourcesPage-wUaQ1fPU.js"
  Delete "$INSTDIR\_up_\web-dist\assets\Spin-BQXIjU8N.js"
  Delete "$INSTDIR\_up_\web-dist\assets\Tabs-D6gwERWD.js"
  Delete "$INSTDIR\_up_\web-dist\assets\Tag-zEy65qZB.js"
  Delete "$INSTDIR\_up_\web-dist\assets\TimeOutline-BYRnCuBd.js"
  Delete "$INSTDIR\_up_\web-dist\assets\Tooltip-FESSsBE2.js"
  Delete "$INSTDIR\_up_\web-dist\assets\TrashOutline-CJMU-kgb.js"
  Delete "$INSTDIR\_up_\web-dist\assets\WarningOutline-Gxb73-XY.js"
  Delete "$INSTDIR\_up_\web-dist\assets\_plugin-vue_export-helper-CQ-tlBKs.js"
  Delete "$INSTDIR\_up_\web-dist\assets\channels-DlPMS6LT.js"
  Delete "$INSTDIR\_up_\web-dist\assets\create-BibQ8p_6.js"
  Delete "$INSTDIR\_up_\web-dist\assets\create-ref-setter-C4J8sofl.js"
  Delete "$INSTDIR\_up_\web-dist\assets\desktopUpdate-nowVNFWy.js"
  Delete "$INSTDIR\_up_\web-dist\assets\detect-BGZdZ1sH.js"
  Delete "$INSTDIR\_up_\web-dist\assets\errors-pcctiyWB.js"
  Delete "$INSTDIR\_up_\web-dist\assets\format-hG0rGgY3.js"
  Delete "$INSTDIR\_up_\web-dist\assets\icp-B8J1p6qA.js"
  Delete "$INSTDIR\_up_\web-dist\assets\index-CDe1A2sC.js"
  Delete "$INSTDIR\_up_\web-dist\assets\index-cgvd0rnP.css"
  Delete "$INSTDIR\_up_\web-dist\assets\institutions-C_iPM3Ug.js"
  Delete "$INSTDIR\_up_\web-dist\assets\jobs-DSfUOwlg.js"
  Delete "$INSTDIR\_up_\web-dist\assets\prop-CUltvu8b.js"
  Delete "$INSTDIR\_up_\web-dist\assets\sources-BI-3owd-.js"
  Delete "$INSTDIR\_up_\web-dist\assets\sse-DowgFZJn.js"
  Delete "$INSTDIR\_up_\web-dist\assets\use-locale-CVu5eU6l.js"
  Delete "$INSTDIR\_up_\web-dist\assets\use-message-CHO40-dy.js"
  Delete "$INSTDIR\_up_\web-dist\brand\icon-256.png"
  Delete "$INSTDIR\_up_\web-dist\brand\icon-512.png"
  Delete "$INSTDIR\_up_\web-dist\brand\icon.svg"
  Delete "$INSTDIR\_up_\web-dist\brand\logo-dark.svg"
  Delete "$INSTDIR\_up_\web-dist\brand\logo-light.svg"
  Delete "$INSTDIR\_up_\web-dist\favicon-32.png"
  Delete "$INSTDIR\_up_\web-dist\favicon.svg"
  Delete "$INSTDIR\_up_\web-dist\index.html"
  RMDir "$INSTDIR\_up_\web-dist\assets"
  RMDir "$INSTDIR\_up_\web-dist\brand"
  RMDir "$INSTDIR\_up_\web-dist"
  RMDir "$INSTDIR\_up_"
qq_cleanup_end:
  Pop $0
qq_cleanup_done:
  ClearErrors
!macroend

!macro NSIS_HOOK_POSTUNINSTALL
  ; Only flag a stale reference to this copy. Never delete a different install.
  Push $0
  ReadRegStr $0 SHCTX "${UNINSTKEY}" "UninstallString"
  StrCmp $0 "$\"$INSTDIR\uninstall.exe$\"" 0 qq_unregistered
  Pop $0
  MessageBox MB_OK|MB_ICONSTOP "Windows 未能移除此安装的卸载记录。$\r$\nWindows could not remove the uninstall entry for this installation." /SD IDOK
  SetErrorLevel 1
  Abort
qq_unregistered:
  Pop $0
  ClearErrors
!macroend

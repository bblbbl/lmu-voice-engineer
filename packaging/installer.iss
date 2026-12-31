; Builds the installer from the folder made by PyInstaller:
;   ISCC /DVersion=0.1.0 packaging\installer.iss

#ifndef Version
  #error Pass the version: /DVersion=0.1.0
#endif
#define Name "LMU Voice Engineer"

[Setup]
; Identifies the program to later versions. Never change it.
AppId={{7D1B8C52-3E0F-4B7A-9A65-5C2E8F41D9B3}
AppName={#Name}
AppVersion={#Version}
AppPublisher=LMU Voice Engineer contributors
AppPublisherURL=https://github.com/bblbbl/lmu-voice-engineer
; Installed for all users: the pronunciation rules may fail to load from a path
; with a Cyrillic user name.
DefaultDirName={autopf}\{#Name}
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=lmu-voice-engineer-{#Version}-setup
SetupIconFile=..\build\icon.ico
UninstallDisplayIcon={app}\{#Name}.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[CustomMessages]
en.DeleteData=Delete the downloaded speech models, the settings and the logs too?
ru.DeleteData=Удалить также скачанные модели речи, настройки и журналы?

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[InstallDelete]
; Files of the previous version that this one no longer has.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\{#Name}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

; Easier to find next to the program.
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\THIRD-PARTY.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\build\THIRD-PARTY-LICENSES.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#Name}"; Filename: "{app}\{#Name}.exe"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\{#Name}.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\{#Name}.exe"; Description: "{cm:LaunchProgram,{#Name}}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[Code]
procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if (Step = usPostUninstall) and not UninstallSilent then
    if MsgBox(CustomMessage('DeleteData'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
    begin
      DelTree(ExpandConstant('{localappdata}\voice-engineer'), True, True, True);
      DelTree(ExpandConstant('{commonappdata}\voice-engineer'), True, True, True);
      DelTree(ExpandConstant('{userappdata}\voice-engineer'), True, True, True);
    end;
end;

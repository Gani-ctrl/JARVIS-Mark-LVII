; Inno Setup Script for Jarvis (Mark LVII)
; Made by Mohit Raj — Based on Mark-LVII by FatihMakes (CC BY-NC 4.0)

#ifndef MyAppVersion
  #define MyAppVersion "0.6.0"
#endif

#define MyAppName "JARVIS"
#define MyAppFullName "JARVIS — MARK LVII"
#define MyAppPublisher "Mohit Raj"
#define MyAppURL "https://github.com/mohitraj8503/Mark-LVII-Jarvis"
#define MyAppExeName "Jarvis.exe"

[Setup]
AppId={{8F4E2C1A-9B3D-4E7F-A123-5C6D7E8F9012}
AppName={#MyAppFullName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppFullName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={localappdata}\Programs\Jarvis
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=JARVIS-Setup
SetupIconFile=..\assets\icons\jarvis.ico
WizardImageFile=..\installer\wizard_large.bmp
WizardSmallImageFile=..\installer\wizard_small.bmp
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Messages]
WelcomeLabel2=This will install [name/ver] on your computer.%n%nMade by Mohit Raj.%nBased on Mark-LVII by FatihMakes (CC BY-NC 4.0).%nFree and non-commercial software.
FinishedLabel=Setup has finished installing [name] on your computer.%n%nMade by Mohit Raj · Based on Mark-LVII by FatihMakes (CC BY-NC 4.0).

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "startupicon"; Description: "Start Jarvis automatically when Windows starts"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
Source: "..\dist\Jarvis\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\assets\icons\jarvis.ico"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\assets\icons\jarvis.ico"; Tasks: desktopicon
Name: "{userstartup}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: startupicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{userappdata}\Jarvis');
    if (not UninstallSilent()) and DirExists(DataDir) then
    begin
      if MsgBox('Do you also want to delete your Jarvis user data (config, API keys, logs, models) in ' + DataDir + '?', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      begin
        DelTree(DataDir, True, True, True);
      end;
    end;
  end;
end;

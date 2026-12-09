; Instalador de Music Downloader (Inno Setup 6)
#ifndef AppVersion
  #define AppVersion "1.3.0"
#endif

[Setup]
AppId={{6E1B7C3A-4F0E-4D8B-9C52-2D5E8A7B1F10}
AppName=Music Downloader
AppVersion={#AppVersion}
AppPublisher=Music Downloader
AppPublisherURL=https://github.com/korvilash/YT-KV
AppSupportURL=https://github.com/korvilash/YT-KV/issues
AppUpdatesURL=https://github.com/korvilash/YT-KV/releases
UninstallDisplayName=Music Downloader
VersionInfoVersion={#AppVersion}
VersionInfoDescription=Instalador de Music Downloader
VersionInfoProductName=Music Downloader
DefaultDirName={autopf}\Music Downloader
DefaultGroupName=Music Downloader
DisableProgramGroupPage=yes
OutputDir=Output
OutputBaseFilename=MusicDownloader-Setup-{#AppVersion}
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\MusicDownloader.ico
Compression=lzma2/max
SolidCompression=no
LZMANumBlockThreads=2
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
WizardImageFile=..\assets\wizard_large_100.bmp,..\assets\wizard_large.bmp
WizardSmallImageFile=..\assets\wizard_small_100.bmp,..\assets\wizard_small.bmp
WizardImageStretch=yes
DisableWelcomePage=no
ShowLanguageDialog=auto
CloseApplications=yes
RestartApplications=no
DisableDirPage=no
UsePreviousAppDir=yes
DirExistsWarning=auto
AppendDefaultDirName=yes
MinVersion=10.0

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\assets\icon.ico"; DestDir: "{app}"; DestName: "MusicDownloader.ico"; Flags: ignoreversion
Source: "..\dist\MusicDownloader\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Music Downloader"; Filename: "{app}\MusicDownloader.exe"; IconFilename: "{app}\MusicDownloader.ico"; AppUserModelID: "KorviLab.MusicDownloader.2"
Name: "{autodesktop}\Music Downloader"; Filename: "{app}\MusicDownloader.exe"; IconFilename: "{app}\MusicDownloader.ico"; AppUserModelID: "KorviLab.MusicDownloader.2"; Tasks: desktopicon

[Run]
Filename: "{app}\MusicDownloader.exe"; Description: "{cm:LaunchProgram,Music Downloader}"; Flags: nowait postinstall skipifsilent

; Los datos de usuario (%APPDATA%\MusicDownloader: ajustes, historial, registros) se conservan al desinstalar.

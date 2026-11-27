[Setup]
AppName=Pitchiluxe Sticky Notes
AppVersion=1.1.0
AppPublisher=Pitchiluxe
AppPublisherURL=https://github.com/pitchiluxe/Pitch-Notes
AppSupportURL=https://github.com/pitchiluxe/Pitch-Notes
AppUpdatesURL=https://github.com/pitchiluxe/Pitch-Notes
AppContact=pitchiluxe@gmail.com
DefaultDirName={autopf}\Pitchiluxe Sticky Notes
DefaultGroupName=Pitchiluxe Sticky Notes
AllowNoIcons=yes
LicenseFile=LICENSE.txt
OutputDir=Output
OutputBaseFilename=PitchNotesSetup
SetupIconFile=icon.ico
WizardStyle=modern
Compression=lzma
SolidCompression=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "dist\Pitchiluxe Sticky Notes.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion

Source: "GPL-3.0.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "QT-LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD-PARTY.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Pitchiluxe Sticky Notes"; Filename: "{app}\Pitchiluxe Sticky Notes.exe"
Name: "{commondesktop}\Pitchiluxe Sticky Notes"; Filename: "{app}\Pitchiluxe Sticky Notes.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Pitchiluxe Sticky Notes.exe"; Description: "{cm:LaunchProgram,Pitchiluxe Sticky Notes}"; Flags: nowait postinstall skipifsilent


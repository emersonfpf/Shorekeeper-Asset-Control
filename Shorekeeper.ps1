<#
.SYNOPSIS
Assistente de Serviços Shorekeeper
Author: Antigravity
Date: 2025-12-16
#>

# --- Self-Elevation ---
$currentUser = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($currentUser)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    try {
        Start-Process -FilePath "powershell.exe" -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`"" -Verb RunAs -ErrorAction Stop
    }
    catch {
        # Usuario cancelou UAC ou politica bloqueou elevacao
    }
    Exit
}

# --- Enforce TLS 1.2+ for HTTPS downloads on all Windows 10/11 builds ---
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
} catch {}

# --- Load WPF Assemblies ---
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Drawing, System.Windows.Forms

# --- Path to Shorekeeper Image ---
$ScriptPath = Split-Path -Parent $MyInvocation.MyCommand.Definition
$ShorekeeperImg = Join-Path $ScriptPath "Shorekeeper.png"

# --- Category Labels (encoding-safe across PowerShell 5.1 & 7+) ---
$CatSeguranca = "Seguran$([char]0x00E7)a"
$CatComunicacao = "Comunica$([char]0x00E7)$([char]0x00E3)o"
$CatMidia = "M$([char]0x00ED)dia"

# --- Data Source (Ninite Apps) ---
$NiniteApps = @(
    # Web Browsers
    @{ Name = "Chrome"; ID = "chrome"; Domain = "google.com"; Category = "Navegadores" },
    @{ Name = "Firefox"; ID = "firefox"; Domain = "mozilla.org"; Category = "Navegadores" },
    @{ Name = "Edge"; ID = "edge"; Domain = "microsoft.com"; Category = "Navegadores" },
    @{ Name = "Opera"; ID = "opera"; Domain = "opera.com"; Category = "Navegadores" },
    @{ Name = "Brave"; ID = "brave"; Domain = "brave.com"; Category = "Navegadores" },
    # Security
    @{ Name = "Malwarebytes"; ID = "malwarebytes"; Domain = "malwarebytes.com"; Category = $CatSeguranca },
    @{ Name = "Avast"; ID = "avast"; Domain = "avast.com"; Category = $CatSeguranca },
    @{ Name = "AVG"; ID = "avg"; Domain = "avg.com"; Category = $CatSeguranca },
    @{ Name = "Spybot 2"; ID = "spybot2"; Domain = "safer-networking.org"; Category = $CatSeguranca },
    @{ Name = "Avira"; ID = "avira"; Domain = "avira.com"; Category = $CatSeguranca },
    @{ Name = "SUPERAntiSpyware"; ID = "super"; Domain = "superantispyware.com"; Category = $CatSeguranca },
    # Messaging
    @{ Name = "Zoom"; ID = "zoom"; Domain = "zoom.us"; Category = $CatComunicacao },
    @{ Name = "Discord"; ID = "discord"; Domain = "discord.com"; Category = $CatComunicacao },
    @{ Name = "Teams"; ID = "teams"; Domain = "microsoft.com"; Category = $CatComunicacao },
    @{ Name = "Pidgin"; ID = "pidgin"; Domain = "pidgin.im"; Category = $CatComunicacao },
    @{ Name = "Thunderbird"; ID = "thunderbird"; Domain = "thunderbird.net"; Category = $CatComunicacao },
    @{ Name = "Trillian"; ID = "trillian"; Domain = "trillian.im"; Category = $CatComunicacao },
    # Storage
    @{ Name = "Dropbox"; ID = "dropbox"; Domain = "dropbox.com"; Category = "Storage" },
    @{ Name = "Google Drive"; ID = "googledrive"; Domain = "google.com"; Category = "Storage" },
    @{ Name = "OneDrive"; ID = "onedrive"; Domain = "microsoft.com"; Category = "Storage" },
    @{ Name = "SugarSync"; ID = "sugarsync"; Domain = "sugarsync.com"; Category = "Storage" },
    # Compression
    @{ Name = "7-Zip"; ID = "7zip"; Domain = "7-zip.org"; Category = "Tools" },
    @{ Name = "WinRAR"; ID = "winrar"; Domain = "rarlab.com"; Category = "Tools" },
    @{ Name = "PeaZip"; ID = "peazip"; Domain = "peazip.github.io"; Category = "Tools" },
    # Media
    @{ Name = "VLC"; ID = "vlc"; Domain = "videolan.org"; Category = $CatMidia },
    @{ Name = "Spotify"; ID = "spotify"; Domain = "spotify.com"; Category = $CatMidia },
    @{ Name = "iTunes"; ID = "itunes"; Domain = "apple.com"; Category = $CatMidia },
    @{ Name = "AIMP"; ID = "aimp"; Domain = "aimp.ru"; Category = $CatMidia },
    @{ Name = "foobar2000"; ID = "foobar"; Domain = "foobar2000.org"; Category = $CatMidia },
    @{ Name = "Winamp"; ID = "winamp"; Domain = "winamp.com"; Category = $CatMidia },
    @{ Name = "MusicBee"; ID = "musicbee"; Domain = "getmusicbee.com"; Category = $CatMidia },
    @{ Name = "Audacity"; ID = "audacity"; Domain = "audacityteam.org"; Category = $CatMidia },
    @{ Name = "K-Lite Codecs"; ID = "klitecodecs"; Domain = "codecguide.com"; Category = $CatMidia },
    @{ Name = "GOM"; ID = "gom"; Domain = "gomlab.com"; Category = $CatMidia },
    @{ Name = "CCCP"; ID = "cccp"; Domain = "cccp-project.net"; Category = $CatMidia },
    @{ Name = "MediaMonkey"; ID = "mediamonkey"; Domain = "mediamonkey.com"; Category = $CatMidia },
    @{ Name = "HandBrake"; ID = "handbrake"; Domain = "handbrake.fr"; Category = $CatMidia },
    # Imaging
    @{ Name = "Krita"; ID = "krita"; Domain = "krita.org"; Category = "Imagem" },
    @{ Name = "Blender"; ID = "blender"; Domain = "blender.org"; Category = "Imagem" },
    @{ Name = "Paint.NET"; ID = "paint.net"; Domain = "getpaint.net"; Category = "Imagem" },
    @{ Name = "GIMP"; ID = "gimp"; Domain = "gimp.org"; Category = "Imagem" },
    @{ Name = "IrfanView"; ID = "irfanview"; Domain = "irfanview.com"; Category = "Imagem" },
    @{ Name = "XnView"; ID = "xnview"; Domain = "xnview.com"; Category = "Imagem" },
    @{ Name = "Inkscape"; ID = "inkscape"; Domain = "inkscape.org"; Category = "Imagem" },
    @{ Name = "FastStone"; ID = "faststone"; Domain = "faststone.org"; Category = "Imagem" },
    @{ Name = "Greenshot"; ID = "greenshot"; Domain = "getgreenshot.org"; Category = "Imagem" },
    @{ Name = "ShareX"; ID = "sharex"; Domain = "getsharex.com"; Category = "Imagem" },
    # Documents
    @{ Name = "Foxit"; ID = "foxit"; Domain = "foxit.com"; Category = "Docs" },
    @{ Name = "LibreOffice"; ID = "libreoffice"; Domain = "libreoffice.org"; Category = "Docs" },
    @{ Name = "SumatraPDF"; ID = "sumatrapdf"; Domain = "sumatrapdfreader.org"; Category = "Docs" },
    @{ Name = "CutePDF"; ID = "cutepdf"; Domain = "cutepdf.com"; Category = "Docs" },
    @{ Name = "OpenOffice"; ID = "openoffice"; Domain = "openoffice.org"; Category = "Docs" },
    # Other
    @{ Name = "Evernote"; ID = "evernote"; Domain = "evernote.com"; Category = "Outros" },
    @{ Name = "Google Earth"; ID = "googleearth"; Domain = "google.com"; Category = "Outros" },
    @{ Name = "Steam"; ID = "steam"; Domain = "steampowered.com"; Category = "Games" },
    @{ Name = "Epic Games"; ID = "epic"; Domain = "epicgames.com"; Category = "Games" },
    @{ Name = "KeePass 2"; ID = "keepass2"; Domain = "keepass.info"; Category = "Tools" },
    @{ Name = "Everything"; ID = "everything"; Domain = "voidtools.com"; Category = "Tools" },
    @{ Name = "NV Access"; ID = "nvda"; Domain = "nvaccess.org"; Category = "Tools" },
    # Utilities
    @{ Name = "AnyDesk"; ID = "anydesk"; Domain = "anydesk.com"; Category = "Tools" },
    @{ Name = "TeamViewer"; ID = "teamviewer"; Domain = "teamviewer.com"; Category = "Tools" },
    @{ Name = "ImgBurn"; ID = "imgburn"; Domain = "imgburn.com"; Category = "Tools" },
    @{ Name = "RealVNC"; ID = "realvnc"; Domain = "realvnc.com"; Category = "Tools" },
    @{ Name = "TeraCopy"; ID = "teracopy"; Domain = "codesector.com"; Category = "Tools" },
    @{ Name = "CDBurnerXP"; ID = "cdburnerxp"; Domain = "cdburnerxp.se"; Category = "Tools" },
    @{ Name = "Revo"; ID = "revo"; Domain = "revouninstaller.com"; Category = "Tools" },
    @{ Name = "Launchy"; ID = "launchy"; Domain = "launchy.net"; Category = "Tools" },
    @{ Name = "WinDirStat"; ID = "windirstat"; Domain = "windirstat.net"; Category = "Tools" },
    @{ Name = "WizTree"; ID = "wiztree"; Domain = "diskanalyzer.com"; Category = "Tools" },
    @{ Name = "Glary"; ID = "glary"; Domain = "glarysoft.com"; Category = "Tools" },
    @{ Name = "InfraRecorder"; ID = "infrarecorder"; Domain = "infrarecorder.org"; Category = "Tools" },
    @{ Name = "Open-Shell"; ID = "openshell"; Domain = "github.com"; Category = "Tools" },
    @{ Name = "CCleaner"; ID = "ccleaner"; Domain = "ccleaner.com"; Category = "Tools" },
    @{ Name = "JDK (Java)"; ID = "adoptopenjdk"; Domain = "java.com"; Category = "Dev" },
    @{ Name = "Python"; ID = "python"; Domain = "python.org"; Category = "Dev" },
    @{ Name = "VS Code"; ID = "vscode"; Domain = "code.visualstudio.com"; Category = "Dev" }
)

$AppList = New-Object System.Collections.ObjectModel.ObservableCollection[Object]
foreach ($app in $NiniteApps) {
    $icon = "https://www.google.com/s2/favicons?sz=32&domain=$($app.Domain)"
    $AppList.Add([PSCustomObject]@{
            Name = $app.Name; ID = $app.ID; Domain = $app.Domain; Category = $app.Category; Icon = $icon; IsChecked = $false
        })
}

# --- XAML UI ---
# We add a 3rd column for Shorekeeper and a Speech Bubble area.
[xml]$xaml = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Shorekeeper System Assistant" Height="700" Width="1140"
        WindowStartupLocation="CenterScreen" ResizeMode="CanResize"
        Background="#0F1014" Foreground="White" FontFamily="Segoe UI">
    
    <Window.Resources>
        <Style TargetType="Button">
            <Setter Property="Background" Value="#1C2030"/>
            <Setter Property="Foreground" Value="#A0C0FF"/>
            <Setter Property="Padding" Value="15,8"/>
            <Setter Property="Margin" Value="5"/>
            <Setter Property="BorderThickness" Value="1"/>
            <Setter Property="BorderBrush" Value="#304060"/>
            <Setter Property="FontSize" Value="13"/>
            <Setter Property="Cursor" Value="Hand"/>
            <Setter Property="Template">
                <Setter.Value>
                    <ControlTemplate TargetType="Button">
                        <Border Background="{TemplateBinding Background}" BorderBrush="{TemplateBinding BorderBrush}" BorderThickness="1" CornerRadius="8">
                            <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
                        </Border>
                        <ControlTemplate.Triggers>
                            <Trigger Property="IsMouseOver" Value="True">
                                <Setter Property="Background" Value="#253050"/>
                                <Setter Property="BorderBrush" Value="#6080FF"/>
                                <Setter Property="Foreground" Value="#FFFFFF"/>
                            </Trigger>
                            <Trigger Property="IsPressed" Value="True">
                                <Setter Property="Background" Value="#4060A0"/>
                            </Trigger>
                        </ControlTemplate.Triggers>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>

        <Style TargetType="TabItem">
            <Setter Property="Background" Value="#12141A"/>
            <Setter Property="Foreground" Value="#7080A0"/>
            <Setter Property="FontSize" Value="14"/>
            <Setter Property="Padding" Value="20,10"/>
            <Setter Property="Template">
                <Setter.Value>
                    <ControlTemplate TargetType="TabItem">
                        <Border Name="Border" BorderThickness="0,0,0,2" BorderBrush="Transparent" Margin="5,0">
                            <ContentPresenter x:Name="ContentSite" VerticalAlignment="Center" HorizontalAlignment="Center" ContentSource="Header" Margin="10,5"/>
                        </Border>
                        <ControlTemplate.Triggers>
                            <Trigger Property="IsSelected" Value="True">
                                <Setter TargetName="Border" Property="BorderBrush" Value="#60A0FF" />
                                <Setter Property="Foreground" Value="#FFFFFF" />
                                <Setter Property="FontWeight" Value="SemiBold" />
                            </Trigger>
                        </ControlTemplate.Triggers>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>

        <!-- App Card Style -->
        <DataTemplate x:Key="AppItemTemplate">
            <Border Background="#161922" BorderBrush="#2A3040" BorderThickness="1" CornerRadius="6" Margin="4" Padding="5" Width="200" Height="60">
                <Grid>
                    <Grid.ColumnDefinitions>
                        <ColumnDefinition Width="40"/>
                        <ColumnDefinition Width="*"/>
                        <ColumnDefinition Width="Auto"/>
                    </Grid.ColumnDefinitions>
                    <Border Grid.Column="0" CornerRadius="4" Background="#EEE" Width="30" Height="30">
                        <Image Source="{Binding Icon}" Stretch="Uniform" Margin="2" RenderOptions.BitmapScalingMode="HighQuality"/>
                    </Border>
                    <StackPanel Grid.Column="1" VerticalAlignment="Center" Margin="8,0,0,0">
                        <TextBlock Text="{Binding Name}" Foreground="#DDEEFF" FontSize="13" FontWeight="SemiBold" TextTrimming="CharacterEllipsis"/>
                        <TextBlock Text="{Binding Category}" Foreground="#667799" FontSize="10"/>
                    </StackPanel>
                    <CheckBox Grid.Column="2" IsChecked="{Binding IsChecked}" VerticalAlignment="Center" Margin="5"/>
                </Grid>
                <Border.Triggers>
                    <EventTrigger RoutedEvent="MouseEnter">
                        <BeginStoryboard>
                            <Storyboard>
                                <ColorAnimation Storyboard.TargetProperty="Background.Color" To="#1E2430" Duration="0:0:0.1"/>
                            </Storyboard>
                        </BeginStoryboard>
                    </EventTrigger>
                    <EventTrigger RoutedEvent="MouseLeave">
                        <BeginStoryboard>
                            <Storyboard>
                                <ColorAnimation Storyboard.TargetProperty="Background.Color" To="#161922" Duration="0:0:0.1"/>
                            </Storyboard>
                        </BeginStoryboard>
                    </EventTrigger>
                </Border.Triggers>
            </Border>
        </DataTemplate>
    </Window.Resources>

    <Grid>
        <Grid.ColumnDefinitions>
            <ColumnDefinition Width="*" />     <!-- Main Content -->
            <ColumnDefinition Width="350" />   <!-- Shorekeeper Sidebar -->
        </Grid.ColumnDefinitions>

        <!-- LEFT: App Interaction -->
        <Grid Grid.Column="0" Margin="20">
            <Grid.RowDefinitions>
                <RowDefinition Height="Auto"/>
                <RowDefinition Height="*"/>
            </Grid.RowDefinitions>

            <!-- Tabs -->
            <TabControl Grid.Row="1" Background="Transparent" BorderThickness="0">
                
                <!-- TAB 1: Maintenance -->
                <TabItem Header="SYSTEM OPS">
                    <StackPanel Margin="10">
                        <TextBlock Text="System Optimization Protocols" FontSize="18" Foreground="#60A0FF" Margin="0,0,0,20"/>

                        <Border Background="#14161C" BorderBrush="#222835" BorderThickness="1" CornerRadius="8" Padding="15" Margin="0,0,0,10">
                            <DockPanel>
                                <Button Name="btnUpdate" DockPanel.Dock="Right" Content="Initiate Scan" Width="120" />
                                <StackPanel>
                                    <TextBlock Text="Windows System Update" FontWeight="Bold" Foreground="#CCDDEE"/>
                                    <TextBlock Text="Silent background processing of security patches." FontSize="12" Foreground="#667788"/>
                                </StackPanel>
                            </DockPanel>
                        </Border>

                        <Border Background="#14161C" BorderBrush="#222835" BorderThickness="1" CornerRadius="8" Padding="15" Margin="0,0,0,10">
                            <DockPanel>
                                <Button Name="btnCleanup" DockPanel.Dock="Right" Content="Purge Data" Width="120" />
                                <StackPanel>
                                    <TextBlock Text="Deep Storage Cleanup" FontWeight="Bold" Foreground="#CCDDEE"/>
                                    <TextBlock Text="Removes obsolete log files and cached artifacts." FontSize="12" Foreground="#667788"/>
                                </StackPanel>
                            </DockPanel>
                        </Border>

                         <Border Background="#14161C" BorderBrush="#222835" BorderThickness="1" CornerRadius="8" Padding="15">
                            <DockPanel>
                                <Button Name="btnTemp" DockPanel.Dock="Right" Content="Clear Cache" Width="120" />
                                <StackPanel>
                                    <TextBlock Text="Temporary File Wipe" FontWeight="Bold" Foreground="#CCDDEE"/>
                                    <TextBlock Text="Clears user/system temp folders safely." FontSize="12" Foreground="#667788"/>
                                </StackPanel>
                            </DockPanel>
                        </Border>
                    </StackPanel>
                </TabItem>

                <!-- TAB 2: App Store -->
                <TabItem Header="REPOSITORY">
                    <Grid>
                        <Grid.RowDefinitions>
                            <RowDefinition Height="Auto"/>
                            <RowDefinition Height="*"/>
                            <RowDefinition Height="Auto"/>
                        </Grid.RowDefinitions>
                        
                        <Grid Grid.Row="0" Margin="0,10">
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition Width="*"/>
                                <ColumnDefinition Width="Auto"/>
                            </Grid.ColumnDefinitions>
                            <TextBox Name="txtSearch" Height="35" Background="#14161C" Foreground="White" BorderBrush="#304060" Padding="10,8" FontSize="14" />
                            <TextBlock Name="txtSearchPlaceholder" IsHitTestVisible="False" Text="Search database..." Margin="12,8,0,0" Foreground="#405060" FontStyle="Italic"/>
                        </Grid>

                        <ListBox Name="lstNiniteApps" Grid.Row="1" Background="Transparent" BorderThickness="0" 
                                 ItemTemplate="{StaticResource AppItemTemplate}" 
                                 ScrollViewer.HorizontalScrollBarVisibility="Disabled">
                            <ListBox.ItemsPanel>
                                <ItemsPanelTemplate>
                                    <WrapPanel Orientation="Horizontal" IsItemsHost="True"/>
                                </ItemsPanelTemplate>
                            </ListBox.ItemsPanel>
                        </ListBox>

                        <Button Name="btnInstallNinite" Grid.Row="2" Content="INSTALL SELECTED PACKAGES" Height="45" Margin="0,15,0,0" Background="#203060" BorderBrush="#4060AA" />
                    </Grid>
                </TabItem>
                
                <!-- TAB 3: Local Install -->
                <TabItem Header="LOCAL LOAD">
                    <Grid Margin="10">
                        <Grid.RowDefinitions>
                            <RowDefinition Height="Auto"/>
                            <RowDefinition Height="*"/>
                            <RowDefinition Height="Auto"/>
                        </Grid.RowDefinitions>
                        
                        <TextBlock Text="External Executable Queue" FontSize="18" Foreground="#60A0FF" Margin="0,0,0,10"/>
                        
                        <ListBox Name="lstCustomApps" Grid.Row="1" Background="#14161C" Foreground="#CCDDEE" BorderBrush="#222835" BorderThickness="1" Margin="0,0,0,10"/>
                        
                        <Grid Grid.Row="2">
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition Width="*"/>
                                <ColumnDefinition Width="*"/>
                            </Grid.ColumnDefinitions>
                            <StackPanel Orientation="Horizontal" Grid.Column="0">
                                <Button Name="btnAddApp" Content="Add File" Width="100"/>
                                <Button Name="btnClearApps" Content="Clear" Width="80"/>
                            </StackPanel>
                            <Button Name="btnInstallCustom" Grid.Column="1" Content="EXECUTE QUEUE" HorizontalAlignment="Right" Width="150" Background="#203060"/>
                        </Grid>
                    </Grid>
                </TabItem>
            </TabControl>
        </Grid>

        <!-- RIGHT: Shorekeeper Interface -->
        <Border Grid.Column="1" Background="#0A0B0E" BorderThickness="1,0,0,0" BorderBrush="#1C2030">
            <Grid>
                <Grid.RowDefinitions>
                    <RowDefinition Height="*" />
                    <RowDefinition Height="Auto" />
                </Grid.RowDefinitions>

                <!-- Image Container -->
                <Grid Grid.Row="0">
                    <Image Name="imgShorekeeper" Stretch="UniformToFill" VerticalAlignment="Bottom" HorizontalAlignment="Center" Opacity="0.9">
                         <!-- Source set in PS script -->
                         <Image.Effect>
                            <DropShadowEffect Color="#4080FF" BlurRadius="20" ShadowDepth="0" Opacity="0.3"/>
                         </Image.Effect>
                    </Image>
                    
                    <!-- Gradient Overlay for Text Readability -->
                    <Border VerticalAlignment="Bottom" Height="250">
                        <Border.Background>
                            <LinearGradientBrush StartPoint="0,0" EndPoint="0,1">
                                <GradientStop Color="Transparent" Offset="0.0"/>
                                <GradientStop Color="#0A0B0E" Offset="1.0"/>
                            </LinearGradientBrush>
                        </Border.Background>
                    </Border>
                </Grid>

                <!-- Dialogue Box -->
                <Border Grid.Row="1" Margin="20" Background="#14161E" BorderBrush="#304060" BorderThickness="1" CornerRadius="0,15,0,15" Padding="20">
                    <StackPanel>
                        <TextBlock Text="SHOREKEEPER" FontSize="12" FontWeight="Bold" Foreground="#4080FF" Margin="0,0,0,10"/>
                        <TextBlock Name="txtDialogue" Text="Systems online. Awaiting your command, Rover." 
                                   FontSize="15" TextWrapping="Wrap" LineHeight="22" Foreground="White" FontFamily="Segoe UI"/>
                    </StackPanel>
                    <Border.Effect>
                        <DropShadowEffect Color="#000" BlurRadius="10" ShadowDepth="5" Opacity="0.5"/>
                    </Border.Effect>
                </Border>
            </Grid>
        </Border>

    </Grid>
</Window>
"@

# --- Load UI ---
$reader = (New-Object System.Xml.XmlNodeReader $xaml)
$window = [Windows.Markup.XamlReader]::Load($reader)

# Clamp window dimensions to the current screen work area (e.g. 1366x768 laptops)
$workArea = [System.Windows.SystemParameters]::WorkArea
if ($window.Width -gt ($workArea.Width * 0.94)) { $window.Width = [Math]::Floor($workArea.Width * 0.94) }
if ($window.Height -gt ($workArea.Height * 0.92)) { $window.Height = [Math]::Floor($workArea.Height * 0.92) }

# --- Find Controls ---
$txtDialogue = $window.FindName("txtDialogue")
$imgShorekeeper = $window.FindName("imgShorekeeper")
$txtSearchPlaceholder = $window.FindName("txtSearchPlaceholder")

# Image Logic
if (Test-Path $ShorekeeperImg) {
    try {
        # Load bitmap to avoid locking file
        $bmp = New-Object System.Windows.Media.Imaging.BitmapImage
        $bmp.BeginInit()
        $bmp.UriSource = New-Object System.Uri($ShorekeeperImg)
        $bmp.CacheOption = "OnLoad"
        $bmp.EndInit()
        $imgShorekeeper.Source = $bmp
    }
    catch {
        $txtDialogue.Text = "Warning: Failed to load Shorekeeper image."
    }
}
else {
    $txtDialogue.Text = "Warning: Shorekeeper visual module not found. Path: $ShorekeeperImg"
}

# Main Controls
$lstNiniteApps = $window.FindName("lstNiniteApps")
$btnInstallNinite = $window.FindName("btnInstallNinite")
$txtSearch = $window.FindName("txtSearch")
$btnUpdate = $window.FindName("btnUpdate")
$btnCleanup = $window.FindName("btnCleanup")
$btnTemp = $window.FindName("btnTemp")
$lstCustomApps = $window.FindName("lstCustomApps")
$btnAddApp = $window.FindName("btnAddApp")
$btnClearApps = $window.FindName("btnClearApps")
$btnInstallCustom = $window.FindName("btnInstallCustom")

# Lists
$AppView = [System.Windows.Data.CollectionViewSource]::GetDefaultView($AppList)
$AppView.SortDescriptions.Add((New-Object System.ComponentModel.SortDescription "Category", [System.ComponentModel.ListSortDirection]::Ascending))
$AppView.SortDescriptions.Add((New-Object System.ComponentModel.SortDescription "Name", [System.ComponentModel.ListSortDirection]::Ascending))
$lstNiniteApps.ItemsSource = $AppView

# --- Shorekeeper Logic ---
function Speak($msg) {
    if ($txtDialogue) { 
        # Typewriter effect (simulated by just changing text instantly for performance in PS)
        $txtDialogue.Text = $msg 
    }
    try { $window.Dispatcher.Invoke([Action] {}, [Windows.Threading.DispatcherPriority]::ContextIdle) } catch {}
}

# Search
$txtSearch.Add_TextChanged({
        $filterText = $txtSearch.Text.Trim()
        if ($txtSearchPlaceholder) {
            if ([string]::IsNullOrEmpty($txtSearch.Text)) {
                $txtSearchPlaceholder.Visibility = [System.Windows.Visibility]::Visible
            }
            else {
                $txtSearchPlaceholder.Visibility = [System.Windows.Visibility]::Collapsed
            }
        }
        if ([string]::IsNullOrWhiteSpace($filterText)) {
            $AppView.Filter = $null
            Speak "Showing complete repository."
        }
        else {
            $AppView.Filter = [Predicate[Object]] { 
                param($item) 
                $t = $filterText.ToLower()
                return ($item.Name.ToLower().Contains($t)) -or ($item.Category.ToLower().Contains($t))
            }
            Speak "Filtering database for '$filterText'..."
        }
    })

# Tasks
$btnUpdate.Add_Click({
        Speak "Connecting to Windows Uplink... Initiating silent background scan. I will monitor the process."
        try {
            Start-Process "usoclient" -ArgumentList "StartScan" -ErrorAction Stop
            Start-Process "usoclient" -ArgumentList "StartInstall" -ErrorAction SilentlyContinue
        }
        catch {
            Start-Process "ms-settings:windowsupdate"
        }
        Start-Sleep -Milliseconds 500
        Speak "Directives sent. The system will now update in the background. You may continue other tasks, Rover."
    })

$btnCleanup.Add_Click({
        Speak "Analyzing storage sectors for redundant data..."
        $StateFlagsPath = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\VolumeCaches"
        $KeyNumber = "1337"
        if (Test-Path $StateFlagsPath) {
            Get-ChildItem $StateFlagsPath | ForEach-Object {
                New-ItemProperty -Path $_.PSPath -Name "StateFlags$KeyNumber" -Value 2 -PropertyType DWord -Force -ErrorAction SilentlyContinue | Out-Null
            }
        }
        Start-Process "cleanmgr.exe" -ArgumentList "/sagerun:$KeyNumber"
        Speak "Cleanup initialization complete. Please approve the administrative prompts if they appear."
    })

$btnTemp.Add_Click({
        Speak "Purging temporary cache..."
        $count = 0
        @( "$env:TEMP", "$env:SystemRoot\Temp" ) | ForEach-Object {
            if (Test-Path $_) {
                Get-ChildItem $_ -Recurse -Force -ErrorAction SilentlyContinue | ForEach-Object {
                    Remove-Item -Path $_.FullName -Force -Recurse -ErrorAction SilentlyContinue 
                    $count++
                }
            }
        }
        Speak "Purge complete. $count temporary artifacts removed from existence."
    })

# Install Ninite
$btnInstallNinite.Add_Click({
        $selected = @($AppList | Where-Object { $_.IsChecked -eq $true })
        if ($selected.Count -eq 0) {
            Speak "Select a package first. I cannot install nothing."
            return
        }

        Speak "Compiling installer for $($selected.Count) applications. Please wait..."
    
        $ids = ($selected | ForEach-Object { $_.ID }) -join "-"
        $url = "https://ninite.com/$ids/ninite.exe"
        $dest = Join-Path $env:TEMP "NiniteInstaller.exe"
    
        try {
            Invoke-WebRequest -Uri $url -OutFile $dest -UseBasicParsing
            Speak "Package acquired. Beginning installation sequence."
        
            Start-Process -FilePath $dest -Wait
        
            Speak "Installation sequence finished successfully. All systems nominal."
        
            foreach ($item in $selected) { $item.IsChecked = $false }
            $AppView.Refresh()
        
        }
        catch {
            Speak "Error detected in download stream. Connection reset."
            [System.Windows.MessageBox]::Show("Erro: $_", "Erro")
        }
    })

# Install Custom
$btnAddApp.Add_Click({
        $dlg = New-Object System.Windows.Forms.OpenFileDialog
        $dlg.Filter = "Executables (.exe)|*.exe;*.msi"
        $dlg.Multiselect = $true
    
        $customPath = $ScriptPath
        if (Test-Path $customPath) { $dlg.InitialDirectory = $customPath }

        if ($dlg.ShowDialog() -eq "OK") {
            foreach ($f in $dlg.FileNames) { $lstCustomApps.Items.Add($f) | Out-Null }
            Speak "Added $([System.IO.Path]::GetFileName($dlg.FileName)) to the queue."
        }
    })

$btnClearApps.Add_Click({ 
        $lstCustomApps.Items.Clear() 
        Speak "Queue cleared."
    })

$btnInstallCustom.Add_Click({
        if ($lstCustomApps.Items.Count -eq 0) { 
            Speak "The queue is empty."
            return 
        }
    
        Speak "Executing local installation queue..."
        foreach ($app in $lstCustomApps.Items) {
            $name = [System.IO.Path]::GetFileName($app)
            Speak "Launching installer: $name"
            try {
                Start-Process -FilePath $app -Wait
            }
            catch { 
                Speak "Failed to launch $name."
            }
        }
        Speak "All local tasks completed."
    })

# --- Run ---
$window.ShowDialog() | Out-Null

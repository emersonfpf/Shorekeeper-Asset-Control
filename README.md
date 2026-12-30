# 🌌 Shorekeeper Asset Control

> **Central de Visualização de Ativos de TI, Telemetria em Tempo Real e Controle Operacional para Windows**

![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-0284C7?style=flat-square&logo=windows)
![Version](https://img.shields.io/badge/Version-4.0%20Visual%20Cockpit-38BDF8?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.10%2B-38BDF8?style=flat-square&logo=python&logoColor=white)
![UI](https://img.shields.io/badge/UI-CustomTkinter%20%2B%20SVG%20Vector%20Engine-1E293B?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-34D399?style=flat-square)

---

## 📌 Visão Geral

O **Shorekeeper Asset Control v4.0** (`shorekeeper-asset-control`) é uma suíte desktop leve e moderna para **inventário, telemetria visual em tempo real e controle operacional de ativos Windows**. Ele transforma qualquer estação de trabalho em um painel visual de alta densidade — com **49 ícones SVG vetoriais** (incluindo logotipos de marcas Windows, AMD, Intel e NVIDIA), **medidores radiais neon**, **gráficos sparkline ao vivo**, exportação executiva em PDF com SVGs inline, análise térmica e gerador de comandos de reinicialização para servidores — consumindo menos de **0,2% de CPU** em repouso.

---

## 🎨 Destaques Visuais (v4.0)
- **Motor Vetorial SVG Puro (`svg_icons.py` + `assets/icons/`)**: 49 arquivos `.svg` reais renderizados com supersampling 4× via Pillow (zero dependências nativas de Cairo/GTK), com cache em memória e injeção inline automática nos relatórios HTML/PDF.
- **Top Command Header Permanente**: Hostname, badge `v4.0`, pílulas ao vivo de CPU / RAM / GPU / Rede, Uptime e exportação PDF em 1 clique sempre visíveis em qualquer aba.
- **Navegação em Pílulas SVG**: 6 abas organizadas (*Ativo*, *Térmica*, *Controle*, *Manutenção*, *Rede* e *Energia*) com ícones claros e feedback visual imediato.
- **Medidores Radiais (`RadialGauge`) & Gráficos ao Vivo (`LiveSparkline`)**: Anéis neon de CPU, RAM e GPU/Bateria + histórico ao vivo de CPU, RAM, Download e Upload.
- **Logotipos Reais de Plataforma**: Detecção automática de CPU (**AMD / Intel**), GPU (**NVIDIA / AMD / Intel**) e **Windows** exibidos com ícones vetoriais oficiais nas fichas do ativo.

---

## ✨ Principais Funcionalidades

### 1. 📊 Ficha Técnica do Ativo (Asset Viewer)
- **Identificação Completa & Inventário**:
  - **Tag do Equipamento (Service Tag / Serial da BIOS)** via `Win32_BIOS`, exibida nas especificações com botão integrado de cópia rápida (`Copiar`).
  - Hostname, Usuário, Domínio, Fabricante, Modelo, Tipo de Chassi (Notebook vs Desktop), Placa-Mãe, Versão/Fornecedor da BIOS e Machine GUID.
  - **Controladores de Vídeo (GPU)** consolidados junto às especificações de hardware.
  - Detecção precisa do Sistema Operacional (Windows 10 / Windows 11, Build exata e Arquitetura).
- **Telemetria em Tempo Real**:
  - Uso dinâmico de CPU (modelo, núcleos físicos/lógicos), Memória RAM, Bateria/Energia, Uptime e unidades de disco.
- **Exportação de Ficha Técnica em PDF Corporativo (A4)**:
  - Gera relatório técnico em **PDF nativo em folha A4 branca** com cabeçalho executivo azul-marinho e destaque da Service Tag.
  - Sem cabeçalhos/rodapés automáticos de navegador (`--no-pdf-header-footer`).
  - Tabelas limpas de identificação, hardware, armazenamento (**Unidade / Volume**, sistema de arquivos, capacidade, usado, livre, ocupação e status — sem gráficos poluídos) e conectividade.
  - Renderização silenciosa via Microsoft Edge / Chrome headless (com suporte também a exportação `.html` e `.txt`).

### 2. 🌡️ Análise Térmica, Estabilidade & Saúde (NOVO)
- **Sensores Multi-Fonte (CPU / GPU / NVMe)**:
  - Leitura automática de **CPU** via HWiNFO64 Shared Memory, LibreHardwareMonitor/OpenHardwareMonitor WMI ou ACPI, sempre combinada com **Frequência Real de Boost (MHz)** e **% de Repouso (C-States)**.
  - Telemetria **GPU NVIDIA nativa** (`nvidia-smi` sem exigir Admin: temperatura, % fan, consumo em Watts, utilização e VRAM).
  - **Saúde Física dos Discos (SMART / NVMe / SSD)**: modelo, tipo, status `Healthy`, temperatura real e nível de desgaste (`Wear %`).
- **Estabilidade de Hardware (24h)**: auditoria automática de erros **`WHEA-Logger`** e reinícios **`Kernel-Power 41`** (ideal para validar undervolt / PBO Curve Optimizer e estabilidade do ativo).
- **Troca Rápida de Plano de Energia**: visualização de Mín/Máx CPU e troca em 1 clique entre *Equilibrado*, *Alto Desempenho* e *Economia*.
- **Caçador de Vilões Térmicos**: identifica processos travando threads em alto uso (impedindo C-states) com destaque visual (`🔴 ≥70%` / `🟡 ≥25%`) e botões rápidos para abrir local ou finalizar.
- **Diagnóstico Inteligente**: recomendações automáticas específicas para o hardware detectado (incluindo CPUs AMD X3D, fluxo de ar, planos de energia e SMART).

### 3. ⚡ Controle Operacional do Dispositivo
- **Elevação Rápida para Administrador**: badge de privilégio e botão `🛡️ Elevar` em 1 clique na barra lateral.
- **Ações Rápidas**: Bloquear sessão, Reiniciar Windows Explorer, Otimizar RAM, Reiniciar, Desligar e **Auditor de Inicialização do Windows (Startup Manager)** para inspecionar e remover itens de inicialização (`HKCU`/`HKLM`/Pasta Startup).
- **Monitor de Processos**: Listagem em tempo real por CPU normalizada e RAM (MB + %), busca por nome/PID e encerramento sob demanda.
- **14 Serviços Essenciais do Windows**: busca instantânea, contador de ativos/parados, tipo de inicialização e controle (*Iniciar, Parar, Reiniciar*) de *Spooler, Windows Update, BITS, Áudio, DHCP, DNS, Wi-Fi/WLAN, Bluetooth, NTP/Horário, Windows Search, SysMain, RDP, WinRM e Firewall Defender*.
- **Atalhos Administrativos**: Gerenciador de Dispositivos, Tarefas, Discos, Rede, Serviços, Eventos, Regedit, Msconfig e assistente complementar `Shorekeeper.ps1` (embutido no `.exe`).

### 4. 🛠 Manutenção & Reparo do Sistema
- **Console ao Vivo Embutido**: Streaming em tempo real sem abrir janelas pretas avulsas, com opções para limpar e copiar log.
- **Rotinas Integradas**: `DISM /RestoreHealth`, `sfc /scannow`, Limpeza Profunda de Disco/Caches, Atualização de Apps via `winget`, agendamento de verificação de disco independente de idioma (`Repair-Volume`/`chkdsk`), criação de Pontos de Restauração, **Varredura Rápida do Windows Defender (`MpCmdRun`)** e **Reparo Completo de Rede (DNS + ARP + TCP/IP)**.

### 5. 🌐 Rede & Conectividade (Filtro Físico + Tráfego ao Vivo)
- **Tráfego ao Vivo (`⬇ Download` / `⬆ Upload`)**, **Gateway & DNS** e consulta sob demanda de **IP Público**.
- **Foco nas Interfaces Reais do Dispositivo**: Exibe exclusivamente a **Placa de Rede Principal (Ethernet)** e a **Placa Wi-Fi (Sem Fio)** físicas, descartando adaptadores virtuais e VPNs.
- **Ping Interativo + Teste Rápido de Porta TCP** (ex.: `443`, `3389`, `22`, `80` com latência em `ms`) e reparos rápidos (**Flush DNS**, **Renovar DHCP** e **Reset Winsock**).

### 6. 🖴 Analisador de Armazenamento (Storage Manager)
- Navegação visual por discos e diretórios com cálculo de tamanho de pastas em multi-thread (background).
- Barras de proporção visual, proteção contra exclusão de pastas críticas do Windows e dupla confirmação.

### 7. ⏱ Agendador de Energia & Gerador de Comandos para Servidores
- **Gerador de Comandos `shutdown` (CLI)**:
  - Calcula o tempo exato em segundos (`/t`) para janelas de manutenção com presets rápidos (*Hoje, Amanhã, Madrugada 03:00, +30m, +1h, +2h, +4h*).
  - Suporta `/r` (reiniciar), `/s` (desligar), `/f` (forçar apps), `/m \\servidor` (remoto) e `/c "..."` (mensagem broadcast).
  - Cópia imediata do comando e do cancelamento (`shutdown /a`).
- Agendador local integrado com contagem regressiva ao vivo.

---

## 📋 Requisitos

- **Sistema Operacional**: Windows 10 ou Windows 11 (64-bit)
- **Execução Portátil (`ShorekeeperAssetControl.exe`)**: **Nenhum requisito externo** — funciona diretamente em qualquer máquina Windows sem Python instalado
- **Desenvolvimento / Recompilação**: Python **3.10 ou superior** (apenas se quiser editar o código-fonte e gerar um novo `.exe`)
- **Navegador (opcional para PDF nativo)**: Microsoft Edge (pré-instalado no Windows), Google Chrome ou Brave (com fallback automático para HTML)

---

## 🚀 Como Usar em Qualquer Máquina

### Uso Direto (Executável Único) ⭐ Recomendado
Dê dois cliques em:
```text
ShorekeeperAssetControl.exe
```
O arquivo já contém o Python, todas as bibliotecas (`customtkinter`, `Pillow`, `psutil`), o ícone, a arte `Shorekeeper.png` e o assistente `Shorekeeper.ps1`. Para usar em outra estação, basta copiar apenas o `ShorekeeperAssetControl.exe` (via pendrive ou rede) e executar — sem instalação e sem abrir janela de CMD.

### Recompilar após Alterações no Código
Em uma máquina com Python 3.10+, dê dois cliques em:
```text
ConstruirPortatil.bat
```
Ele cria um ambiente limpo, recompila o `ShorekeeperAssetControl.exe` diretamente na raiz do projeto e limpa os temporários de build automaticamente.

### Execução via Código-Fonte (Desenvolvimento)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
.\.venv\Scripts\pythonw.exe main.py
```

---

## 📁 Estrutura do Projeto

```text
shorekeeper-asset-control/
├── ShorekeeperAssetControl.exe  # Executável único portátil v4.0 (pronto para uso em qualquer Windows)
├── main.py                      # Código-fonte principal (UI v4.0, telemetria, PDF, rede, armazenamento e agendador)
├── svg_icons.py                 # Motor vetorial SVG 4x, IconBank, RadialGauge e LiveSparkline
├── assets/
│   └── icons/                   # Biblioteca com 49 ícones SVG vetoriais (embutidos no .exe)
├── Shorekeeper.ps1              # Assistente complementar WPF/Ninite (embutido no .exe)
├── Shorekeeper.png              # Arte da assistente exibida na barra lateral (embutida no .exe)
├── Shorekeeper.ico              # Ícone multi-resolução da aplicação (embutido no .exe)
├── ConstruirPortatil.bat        # Script para recompilar o executável único na raiz
├── requirements.txt             # Dependências Python para desenvolvimento/build
├── .gitignore                   # Regras de arquivos ignorados pelo Git
├── LICENSE                      # Licença MIT
└── README.md                    # Documentação do projeto
```

---

## 📄 Licença & Créditos

- Distribuído sob a licença **MIT**. Consulte o arquivo [LICENSE](LICENSE) para mais detalhes.
- A imagem `Shorekeeper.png` representa a personagem *Shorekeeper* do jogo *Wuthering Waves* (propriedade da Kuro Games), utilizada exclusivamente para fins de personalização visual não comercial.

# 🌌 Shorekeeper Asset Control

> **Central de Visualização de Ativos de TI, Telemetria em Tempo Real e Controle Operacional para Windows**

![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-0284C7?style=flat-square&logo=windows)
![Python](https://img.shields.io/badge/Python-3.10%2B-38BDF8?style=flat-square&logo=python&logoColor=white)
![UI](https://img.shields.io/badge/UI-CustomTkinter-1E293B?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-34D399?style=flat-square)

---

## 📌 Visão Geral

O **Shorekeeper Asset Control** (`shorekeeper-asset-control`) é uma suíte desktop leve e moderna para **inventário, auditoria e controle operacional de ativos Windows**. Ele transforma qualquer estação de trabalho em um ativo transparente, oferecendo telemetria ao vivo, exportação de fichas técnicas executivas em PDF, diagnósticos de rede e armazenamento, manutenção do sistema e gerador de comandos de reinicialização para servidores — tudo em uma interface escura inspirada na personagem *Shorekeeper* (Wuthering Waves).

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

### 2. ⚡ Controle Operacional do Dispositivo
- **Ações Rápidas**: Bloquear sessão, Reiniciar Windows Explorer, Otimizar RAM, Reiniciar e Desligar com confirmação.
- **Monitor de Processos**: Listagem em tempo real por CPU/RAM, busca por nome/PID e encerramento sob demanda.
- **Controle de Serviços do Windows**: Status e controle (*Iniciar, Parar, Reiniciar*) de serviços essenciais (*Spooler, Windows Update, Áudio, DHCP, Windows Search, SysMain*).
- **Atalhos Administrativos**: Gerenciador de Dispositivos, Tarefas, Discos, Rede, Serviços, Eventos, Regedit, Msconfig e assistente complementar `Shorekeeper.ps1` (instalador em lote via Ninite).

### 3. 🛠 Manutenção & Reparo do Sistema
- **Console ao Vivo Embutido**: Streaming em tempo real sem abrir janelas pretas avulsas, com opções para limpar e copiar log.
- **Rotinas Integradas**: `DISM /RestoreHealth`, `sfc /scannow`, Limpeza Profunda de Disco/Caches, Atualização de Apps via `winget`, agendamento de `chkdsk` e criação de Pontos de Restauração.

### 4. 🌐 Rede & Conectividade (Filtro Físico Inteligente)
- **Foco nas Interfaces Reais do Dispositivo**: Exibe exclusivamente a **Placa de Rede Principal (Ethernet)** e a **Placa Wi-Fi (Sem Fio)** físicas.
- Descarta automaticamente adaptadores virtuais, VPNs e interfaces de terceiros (*VirtualBox, VMware, WSL, Hyper-V, Docker, Tailscale, ZeroTier, OpenVPN, etc.*) por validação física (`Get-NetAdapter -Physical`), filtro de OUI de MAC e sub-redes virtuais.
- Mostra status real (incluindo cabo desconectado / APIPA), IPv4, MAC, velocidade de link, teste de Ping interativo e reparos rápidos (**Flush DNS**, **Renovar DHCP** e **Reset Winsock**).

### 5. 🖴 Analisador de Armazenamento (Storage Manager)
- Navegação visual por discos e diretórios com cálculo de tamanho de pastas em multi-thread (background).
- Barras de proporção visual e exclusão segura com dupla confirmação.

### 6. ⏱ Agendador de Energia & Gerador de Comandos para Servidores
- **Gerador de Comandos `shutdown` (CLI)**:
  - Calcula o tempo exato em segundos (`/t`) para janelas de manutenção com presets rápidos (*Hoje, Amanhã, Madrugada 03:00, +30m, +1h, +2h, +4h*).
  - Suporta `/r` (reiniciar), `/s` (desligar), `/f` (forçar apps), `/m \\servidor` (remoto) e `/c "..."` (mensagem broadcast).
  - Cópia imediata do comando e do cancelamento (`shutdown /a`).
- Agendador local integrado com contagem regressiva ao vivo.

---

## 📋 Requisitos

- **Sistema Operacional**: Windows 10 ou Windows 11 (64-bit)
- **Python**: 3.10 ou superior
- **Navegador (opcional para PDF nativo)**: Microsoft Edge (pré-instalado no Windows) ou Google Chrome

---

## ⚙️ Instalação

1. **Clone o repositório:**
   ```powershell
   git clone https://github.com/emersonfpf/Shorekeeper-Asset-Control.git
   cd Shorekeeper-Asset-Control
   ```

2. **Crie e ative um ambiente virtual (recomendado):**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. **Instale as dependências:**
   ```powershell
   pip install -r requirements.txt
   ```

---

## 🚀 Como Iniciar

### Opção 1: Inicialização 100% Silenciosa (Sem janelas de CMD) ⭐ Recomendado
Dê dois cliques em:
```text
IniciarShorekeeper.vbs
```
Inicia a aplicação instantaneamente sem abrir prompt de comando, com a janela centralizada na tela.

### Opção 2: Inicializador com Verificação Automática de Dependências
Dê dois cliques em:
```text
IniciarShorekeeper.bat
```
Valida/instala os pacotes necessários (`customtkinter`, `Pillow`, `psutil`), dispara a interface via `pythonw.exe` e fecha o terminal automaticamente.

### Opção 3: Linha de Comando
```powershell
.\.venv\Scripts\pythonw.exe main.py
```

---

## 📁 Estrutura do Projeto

```text
shorekeeper-asset-control/
├── main.py                  # Aplicação principal (UI, telemetria, PDF, rede, armazenamento e agendador)
├── Shorekeeper.ps1          # Assistente complementar WPF em PowerShell (instalação de utilitários via Ninite)
├── IniciarShorekeeper.vbs   # Inicializador 100% silencioso (sem abrir janela de CMD)
├── IniciarShorekeeper.bat   # Inicializador com verificação automática de dependências
├── Shorekeeper.png          # Arte da assistente exibida na barra lateral
├── requirements.txt         # Dependências Python
├── .gitignore               # Regras para ignorar ambientes virtuais, caches e relatórios gerados
├── LICENSE                  # Licença MIT
└── README.md                # Documentação do projeto
```

---

## 📄 Licença & Créditos

- Distribuído sob a licença **MIT**. Consulte o arquivo [LICENSE](LICENSE) para mais detalhes.
- A imagem `Shorekeeper.png` representa a personagem *Shorekeeper* do jogo *Wuthering Waves* (propriedade da Kuro Games), utilizada exclusivamente para fins de personalização visual não comercial.

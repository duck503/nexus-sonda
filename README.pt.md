<p align="center"><img src="Nexus-Sonda/share/icons/nexus-sonda-icon.png" alt="Nexus Sonda" width="180" /></p>

<p align="center">🌐 <a href="README.md">English</a> · <a href="README.es.md">Español</a> · <b>Português</b></p>

> A versão em inglês ([README.md](README.md)) é a de referência. Em caso de diferença, vale a inglesa.

# 🚀 Nexus Sonda

**Utilitário multiplataforma (GUI + CLI) para baixar, verificar, gravar, atualizar sem destruir dados e manter unidades PSBBN — APA ou APA+exFAT — em microSD, USB, SSD e HDD.**

| Plataforma                                             | Estado                                                                    |
|:------------------------------------------------------ |:------------------------------------------------------------------------- |
| 🐧 **Linux** (baseadas em Debian e distribuições padrão) | **Estável** — plataforma de referência                                  |
| 🪟 **Windows 11** (x86-64)                              | **Prévia experimental** — veja [Estado e segurança no Windows](Nexus-Sonda/docs/WINDOWS.md) |

> [!IMPORTANT]
> **O Windows é uma prévia experimental.** O caminho de escrita foi validado em hardware real (vários adaptadores USB, três cartões microSD, dois HDDs mecânicos e um SSD), mas **não** em toda a variedade de pontes USB/SD nem de unidades de estado sólido. Gravar **apaga o dispositivo de destino**: faça backup dos seus dados e teste antes com um **cartão ou disco de sacrifício**. Por favor, relate seus resultados com um [Relatório de hardware](../../issues/new/choose). Veja [Estado e segurança no Windows](Nexus-Sonda/docs/WINDOWS.md).

O **Nexus Sonda** dá prioridade à portabilidade, à simplicidade e à compatibilidade, e honra com o devido respeito as fontes originais e os projetos da comunidade nos quais se baseia. Seu lema resume essa filosofia:

> *"If I have learned anything today, it is because I have stood on the shoulders of Giants."*
> — *Nexus Sonda variant on `newton/gravity` (`v0.9.8-rc3`)*

---

## 🎯 Objetivo do projeto

Preparar cartões microSD, SSDs e HDDs internos ou externos para o PSBBN (validado originalmente em um PS2 Slim com uma modificação IDE/ATA para microSD, e também em PS2 Fat), com proteção da unidade do sistema em várias camadas, atualizações do sistema sem destruir dados, limpeza automática de `.Trash-*` e conversão de capas — e oferecer o mesmo motor como um **backend aberto e programável** para ferramentas de terceiros.

> ⚠️ **Gravar um disco bruto apaga a unidade selecionada.** O Sonda bloqueia as unidades do sistema e verifica cada escrita, mas o destino é você quem escolhe. No Windows, leia antes [docs/WINDOWS.md](Nexus-Sonda/docs/WINDOWS.md) e ensaie com um disco virtual.

---

## ✨ Principais recursos

- **Gravação universal do PSBBN (com Iris):**
  - **PSBBN Nexus** — baixa as últimas edições oficiais do GitHub, verifica o SHA-256, grava, expande a partição de dados `exFAT` (cluster de `32K`, rótulo `nexus`) para 100 % da capacidade, cria as pastas do OPL/PS1 (`DVD`, `CD`, `POPS`, `VCD`, `ART/PSBBN`, `ART/SCROLL`, `VMC`) e finaliza o cabeçalho APA.
  - **PSBBN Definitive** — clona/atualiza e inicia o instalador oficial do CosmicScale em um diretório isolado (Linux).
  - **Imagem local (guiada pelo Iris)** — processa `.img`, `.img.xz`, `.zip`, `.7z`, `.tar.gz` com extração limitada, detecção automática da estrutura (`Hybrid APA+exFAT`, `Pure APA Native`) e inspeção somente leitura da partição 3.
- **Atualizações do sistema sem destruir dados** (`--update-sys`) — reescreve apenas a região de sistema do PSBBN nas unidades híbridas; seus jogos `exFAT`, capas e cartões de memória virtuais não são tocados.
- **Diagnóstico e recuperação com o Iris** (`--detect`, `--inspect`, `--fix-checksum`) — inspeção MBR/APA/exFAT somente leitura, exportação JSON e reparo do cabeçalho APA com cópia automática do setor 0.
- **Segurança da unidade em várias camadas e E/S limitada:** bloqueio da unidade do sistema, verificações de barramento e de bloqueio de volume, monitoramento de remoção a quente, escritas limitadas de `8 MiB` (transferências de `64 KiB` e descarga periódica no Windows), novas tentativas apenas em erros transitórios, setor 0 gravado por último e verificação SHA-256 posterior `fast` ou bit a bit `strict`.
- **Recursos extras e manutenção:** **Trash Cleaner** (correção de *Games Unavailable*), volume **PSXCore** e cartões de memória.
- **Interface multilíngue e temas:** English, Español, Português · Escuro/Claro · escala de interface ajustável (com suporte a DPI no Windows) · verificação de atualizações opcional, verificada com SHA-256.

---

## 🛠️ Início rápido

Baixe uma compilação em **[Releases](../../releases)**. Execute como usuário normal: o Sonda pede a elevação de privilégios por conta própria quando uma escrita precisa dela. Só são oficiais os arquivos anexados a uma Release e listados em `SHA256SUMS.txt`: verifique-os como descrito em [SECURITY.md](SECURITY.md).

### Linux

1. **AppImage System** (`Nexus-Sonda-vX.Y.Z-System-x86_64.AppImage`) — leve, usa o Python 3 + Tkinter do seu sistema.
2. **AppImage Portable** (`Nexus-Sonda-vX.Y.Z-Portable-x86_64.AppImage`) — inclui seu próprio Python.

```bash
chmod +x Nexus-Sonda-v*-x86_64.AppImage        # os navegadores removem o bit de execução
./Nexus-Sonda-v*-x86_64.AppImage
./Nexus-Sonda-v*-x86_64.AppImage --install-desktop   # entrada de menu e ícone (opcional)
```

> **Ubuntu 24.04+ / Debian 13+:** se faltar `libfuse.so.2`, execute `sudo apt install libfuse2t64` (`libfuse2` em versões anteriores) ou use `--appimage-extract-and-run`.

### Windows 11 (prévia experimental)

As compilações do Windows são uma **prévia**: vêm dentro da release, mas ainda não são consideradas estáveis.

1. Baixe `Nexus-Sonda-vX.Y.Z-windows-x86_64.zip` e confira com `SHA256SUMS.txt`.
2. Extraia e execute `nexus-sonda.exe` (a elevação UAC é solicitada automaticamente). `nexus-sonda-cli.exe` é o mesmo programa em versão de console, para terminais e scripts.
3. **Antes de tocar em um cartão real**, ensaie com um disco virtual (VHD) criado com o `diskpart` — veja [docs/WINDOWS.md](Nexus-Sonda/docs/WINDOWS.md).

### Linha de comando

```bash
./bin/nexus-sonda --list-disks --json                                   # onde posso gravar?
./bin/nexus-sonda --detect sample.img.xz                                # o que é esta imagem?
sudo ./bin/nexus-sonda --flash-clean --img sample.img --dev /dev/sdX --verify fast --dry-run --json
sudo ./bin/nexus-sonda --flash-clean --img sample.img --dev /dev/sdX --verify strict --confirm
```

```powershell
PS> .\nexus-sonda-cli.exe --flash-clean --img .\sample.img --dev \\.\PhysicalDrive3 --dry-run --json
```

Referência completa: **[docs/CLI.md](Nexus-Sonda/docs/CLI.md)** · Integradores: **[docs/DEVELOPERS.md](Nexus-Sonda/docs/DEVELOPERS.md)**.

### Dependências

|             | Necessárias                                                                                                             | Opcionais            |
|:----------- |:----------------------------------------------------------------------------------------------------------------------- |:-------------------- |
| **Linux**   | `python3`, `python3-tk`, `git`, `fdisk`/`sfdisk`, `exfatprogs` (`mkfs.exfat`), `parted`, `util-linux` (`lsblk`), `curl` | `p7zip-full` (`.7z`) |
| **Windows** | nenhuma (`.exe` autocontido)                                                                                            | —                    |

---

## 📦 O que há dentro?

```text
bin/        nexus-sonda, nexus-sonda.py, nexus-sonda.cmd      pontos de entrada da CLI
gui/        Aplicação Tkinter                                 launcher.py, app.py, tab_*.py
lib/        goldendisk.py  iris.py  dtr.py  fetch_release.py  motores de gravação/inspeção/verificação/download
lib/ssr/    rawdev, mbr, exfat, disks, platform_{posix,win}   biblioteca MIT de E/S bruta e segurança
share/      lang/{en,es,pt}.lang  profiles/  icons/           idiomas e perfis de distribuição
docs/       CLI.md  DEVELOPERS.md  WINDOWS.md                 documentação
tests/      suíte pytest, simulação Win32                     testes sem hardware
devkit/     rex.py                                            ferramenta para integradores: cortar uma imagem APA+exFAT (Linux)
testkit/    windows/ kit guiado de testes de hardware         para testadores do Windows (veja docs/TESTING.md)
```

---

## 🔌 Backend aberto

Além da GUI, o Nexus Sonda é um **backend aberto, seguro e reutilizável** para gravar e manter unidades PSBBN/APA. Oferece um **Contrato v2** estável (`"schema_version": 2`): JSON determinístico em `stdout`, progresso por linhas em `stderr`, códigos de saída fixos (`0, 2, 3, 4, 5, 6`) e etapas obrigatórias `--dry-run`/`--confirm`. Veja o [Guia para desenvolvedores e integradores](Nexus-Sonda/docs/DEVELOPERS.md).

---

## 📜 Marcos das versões

- **v0.6.0 — *"LOI Protocol"* (em desenvolvimento):** Windows rumo ao estável. As compilações internas alpha e beta não são publicadas; a primeira versão pública desta linha será a `0.6.0-rc.1`. Caminho: `alpha` → `beta` (matriz de VHD + teste com dispositivo de sacrifício idêntico ao Linux) → `rc` (≥ 3 modelos de ponte USB/SD com resultado OK) → estável. Critérios em [docs/WINDOWS.md](Nexus-Sonda/docs/WINDOWS.md#5-promotion-criteria-experimental--beta--stable).

- **v0.5.0 — *"Iris Tribute"*:** Linux estável. Inspetor **Iris** unificado, motor de E/S limitada em uma única passada (`dtr.py`), fluxo guiado de imagem local, pedido de sudo integrado, diagnóstico do Iris com cópia do setor 0, `--update-sys` sem destruir dados.

  **Prévia do Windows:** E/S Win32 bruta reforçada (transferências de 64 KiB, descarga periódica, novas tentativas seguras, setor 0 por último), GUI com suporte a DPI, procedimento de ensaio com VHD e kit guiado de testes para testadores. Caminho de promoção em [docs/WINDOWS.md](Nexus-Sonda/docs/WINDOWS.md#5-promotion-criteria-experimental--beta--stable).

- **v0.4.0 — *"Hello Moon"*:** GUI modular com barra lateral, PSBBN Nexus e imagens próprias, `--update-nexus`, sincronização de capas, modo Portable, ExtraLab.

- **v0.3.x-alpha — *"Nexus Inspiration"*:** primeiro lançador gráfico, integração com o Orbit PS2 Manager (AppImage e Wine), suporte a PS1 (`PSXCore`), limpeza automática de `.Trash-*`.

- **v0.2.0-alpha — *"Thx CosmicScale"*:** download dinâmico de releases do GitHub, proteção contra escrita na unidade do sistema, atualizações sem destruir dados graças à estrutura APA-Jail do **Berion** e ao trabalho de **Pink1/Bucanero** sobre o checksum do cabeçalho APA.

- **v0.1.0-alpha — *"Hello World!"*:** protótipo inicial em Bash (imagem base com `dd` + `exfat-metadata.bin` estático).

- **v0.0.1-prealpha — *"Emperor Zurg's Broken Window"*:** versão gênese (`sysreq: tea >= 1 | windows_logic == NULL | debian_sanity == true` 🤨).

Detalhes de cada versão: [CHANGELOG.md](Nexus-Sonda/CHANGELOG.md).

---

## 🙏 Créditos e agradecimentos ao ecossistema

O **Nexus Sonda** se baseia no trabalho da comunidade de homebrew e preservação do PlayStation 2.

### Agradecimentos especiais

- **[dnunezx](https://github.com/dnunezx)** — Criador do **[PSBBN Nexus](https://github.com/Project-KOVA/psbbn-Nexus)** e do **[Orbit LUNA Edition](https://github.com/dnunezx/OrbitPS2-Manager-LUNA-edition)**, pela arquitetura do sistema Nexus e por acolher com gentileza esta ferramenta independente.
- **[ViZoR RetroGames](https://www.youtube.com/@ViZoRRetrogames)** — Sua cobertura da cena do PS2 e suas reportagens deram a inspiração inicial desta ferramenta e foram o ponto de partida para torná-la multiplataforma (cross-platform).

### Ecossistema e bases fundamentais

- **[CosmicScale](https://github.com/CosmicScale)** — Criador do **[PSBBN Definitive Project](https://github.com/CosmicScale/PSBBN-Definitive-Project)** e do Art Database.
- **[ReNavi](https://github.com/ReNavi-ps2/renavi)** — Distribuição emergente de PS2 broadband/navegação que inspira o futuro suporte multiperfil.
- **Berion** — Desenvolveu o **[APA-Jail](https://github.com/ps2homebrew/Open-PS2-Loader/issues/519)**, a estrutura híbrida que mantém as partições de sistema APA nativas e um volume `exFAT` legível em um PC em uma única unidade.
- **Pink1 e [Bucanero](https://github.com/bucanero)** — Autores do **[APA Partition Header Checksumer](https://github.com/pink1stools/APA-Partition-Header-Checksumer)** (e de sua versão para Linux).
- **[Luden02](https://github.com/Luden02)** — Criador do **[OrbitPS2 Manager](https://github.com/Luden02/OrbitPS2-Manager)** (AppImage nativa para Linux).
- **[El_Isra](https://github.com/israpps)** — Desenvolvedor do **[PS2BBL](https://github.com/israpps/playstation2-basic-bootloader)** e de ferramentas essenciais de homebrew para PS2.
- **[hdl_dump](https://github.com/ps2homebrew/hdl-dump)** — de **Bobi B.** e colaboradores. Foi consultado como referência sobre como as tabelas APA do PS2 são validadas; nada dele está incluído.
- **Equipe FMCB / FHDB** — Criadores e mantenedores do **FreeMcBoot** e do **FreeHDBoot**.
- **[uyjulian](https://github.com/uyjulian), [amnemonic](https://github.com/amnemonic), [pcm720](https://github.com/pcm720) e [DanielFergisz](https://github.com/danielFergisz)** — Engenharia reversa, ferramentas de gravação SPI (`fc1307-tools`) e firmware personalizado que habilita o **LBA48** (> 128 GiB) e o suporte a HDD SCE nos adaptadores IDE para microSD **FC1307/FC1307A**.
- **Ecossistema PS2 original** — **[pcm720](https://github.com/pcm720)** (`OSDMenu`), **Matteo Turri** (`open-bn`), **vitas155**, Ifcaro / jimmikaelkael / Polo (**[Open PS2 Loader](https://github.com/ps2homebrew/open-ps2-loader)**), **[Maximus32](https://github.com/ps2max32)** (**[Neutrino](https://github.com/ps2max32/neutrino)**), **OPL Manager** e a comunidade **[PS2DEV](https://github.com/ps2dev)**.

---

## 💬 Comentários, erros e sugestões

Relatórios de erros, **notas de compatibilidade de hardware** (adaptadores SD/microSD/USB-SATA — por favor, use o modelo de issue *Hardware report*) e sugestões são muito bem-vindos em **[GitHub Issues](../../issues)**.

O Nexus Sonda é um projeto comunitário de entusiastas, mantido nas horas vagas — obrigado pela paciência. 🍵

---

## ⚖️ Licença e aviso legal

- **Nexus Sonda** (este programa): Copyright (C) 2026 duck503 and Nexus Sonda contributors.
  Licenciado sob a **MIT License** (veja `LICENSE`).
- **PSXCore** (arquivos incluídos usados para criar os cartões de memória virtuais de PS1 e o volume PSXCore):
  Copyright (C) 2026 **Danny Nunez (`dnunezx`)**. Licenciado sob a **Academic Free License v3.0**
  (veja `share/licenses/PSXCore-LICENSE.txt` e `share/licenses/AFL-3.0.txt`).
  O Nexus Sonda trabalha com o projeto **PSBBN Nexus** do mesmo autor; não faz parte desse projeto.
- **Material de referência consultado, não distribuído:** as fontes que lemos para entender os formatos (APA-Jail, exFAT, hdl_dump e outras) estão listadas em `share/licenses/THIRD_PARTY_NOTICES.md`. Nada delas está incluído.
- **Outros componentes de terceiros** (Python, Tcl/Tk, certifi e outros) mantêm suas próprias licenças.
  Veja `share/licenses/THIRD_PARTY_NOTICES.md`.
- **Marcas e arquivos proprietários:** *PlayStation*, *PlayStation 2* e *PlayStation Broadband Navigator*
  são marcas da Sony Interactive Entertainment Inc. Este é um projeto comunitário independente, sem
  vínculo com a Sony nem com a NASA, e sem aprovação delas. Ícone inspirado nas missões Pioneer e Voyager da NASA.
  O Nexus Sonda não hospeda nem distribui arquivos proprietários da Sony/PlayStation.
- **Aviso:** gravar um disco bruto apaga todos os dados da unidade de destino. Use por sua conta e risco.

# Island Dynamic

Uma **ilha digital para o Windows 10 e 11**, no estilo da Dynamic Island: uma cápsula preta no topo da tela que se abre com animações quando algo acontece ou quando você clica.

![A ilha em repouso, no topo da tela](docs/imagens/padrao.png)

![A ilha aberta, com hora, volume e botões](docs/imagens/menu.png)

> Projeto pessoal, em português, em fase inicial. Uso **não comercial** (veja [Licenças](#licenças)).

## Instalar

### [⬇️ Baixar o instalador](https://github.com/ViniciusVilelaRufini/Island-Dynamic/releases/latest/download/Instalar-Ilha.exe)

1. **Baixe** o arquivo no link acima.
2. **Dê dois cliques** em `Instalar-Ilha.exe`, na pasta Downloads.
3. **Clique em Instalar** e espere. No fim, a ilha aparece no topo da tela.

![Janela do instalador, com um botão Instalar](docs/imagens/instalador.png)

**Você precisa de:** Windows 10 ou 11 de 64 bits, 4 GB livres e internet. O instalador baixa cerca de 1,5 GB. Não precisa da senha de administrador, e ele não mexe no login do Windows.

**Apareceu “O Windows protegeu o computador”?** É esperado: o Windows avisa sobre programas novos que não têm assinatura paga, e este não tem. Se você baixou por esta página, clique em **Mais informações** e depois em **Executar assim mesmo**. Se baixou de outro lugar, não abra.

### Deu problema?

| O que aconteceu | O que fazer |
|---|---|
| O navegador não quer baixar | Nos downloads do navegador, abra o menu do arquivo e escolha **Manter**. |
| A instalação parou ou a internet caiu | Clique em **Tentar de novo** ou abra o instalador outra vez. Ele continua de onde parou. |
| O Windows não deixa abrir de jeito nenhum | Alguns PCs, como os de escola ou trabalho, bloqueiam programas sem assinatura. Neles, a ilha não vai funcionar. |
| Fechei a ilha e ela sumiu | Abra pelo ícone **Ilha**, na área de trabalho ou no menu Iniciar. |
| Quero atualizar | Clique com o botão direito na ilha → **Sobre** → **Procurar** e depois **Atualizar**. Se a sua versão for antiga e não tiver esse botão, baixe e abra o instalador de novo. |
| Quero remover | Baixe e abra o instalador de novo. Ele mostra o botão **Remover a ilha**. |
| As mensagens do WhatsApp não aparecem | Clique com o botão direito na ilha → **Contas**: a linha do WhatsApp diz o que falta. Use o aplicativo da Microsoft Store, não o do navegador, e deixe ele aberto. Dentro do WhatsApp, em **Configurações → Notificações**, deixe os avisos ligados. Só aparecem mensagens novas, e as conversas silenciadas não avisam. |
| Outra coisa | Conte em [Issues](https://github.com/ViniciusVilelaRufini/Island-Dynamic/issues). O botão **Ver detalhes** abre o relatório da instalação; tire o seu nome dele antes de colar. |

## O que ela faz

- **Falar com a IA:** clique no microfone ou aperte **Ctrl + Windows** e peça em voz alta. Ela responde falando e pode abrir programas, pesquisar e usar o computador.
- **Chat:** clique na bolinha com o balão, ao lado da ilha, para conversar por escrito.
- **Música e vídeo:** capa, título e controles do que estiver tocando (Spotify, navegador ou outro player).
- **WhatsApp:** mostra as mensagens que chegam, com a foto da pessoa, junta tudo em conversas e sugere respostas.
- **Gmail:** avisa quando chega e-mail na aba Principal e deixa responder dali.
- **Spotify:** suas playlists e as próximas músicas. Clique para tocar. Precisa do Premium.
- **Discord:** quem está na chamada, mudo, ensurdecer e sair.
- **Claude Code e Antigravity:** cada sessão aberta, o que ela está fazendo agora, os últimos passos e os agentes trabalhando. Clique em uma sessão para ver os detalhes.
- **Resumo do dia:** de manhã, um aviso com os compromissos, as mensagens e os e-mails que pedem atenção.
- **Modo foco:** um timer em que os avisos da ilha ficam guardados para depois. Os do próprio Windows continuam.
- **Texto selecionado:** traduz, resume ou explica o texto marcado em outro programa.
- **Seus botões:** escolha quais aparecem e em que ordem, e crie atalhos para programas e sites.
- **Bandeja de arquivos:** arraste um arquivo até a ilha para deixar guardado e depois arraste para outra pasta, um e-mail ou uma conversa.
- **Copiados há pouco:** os últimos textos, imagens e arquivos que você copiou. Clique em um para usar de novo.
- **Capturar parte da tela:** marque um pedaço da tela e a IA copia o texto, explica ou traduz.
- **Próxima reunião:** contagem regressiva na ilha e um botão **Entrar** para o Google Meet, o Teams ou o Zoom.
- **Meu PC:** processador, memória, disco, bateria e aparelhos Bluetooth.
- **Downloads e cópias:** uma barrinha na ilha. Nas cópias do Windows ela mostra a porcentagem; nos downloads, quanto já baixou.
- **Botão •••:** no menu, mostra todas as funções que não estão na fileira principal.
- **Cores e plugins:** mude a cor da ilha e crie as suas próprias funções.
- **Também:** timer, volume e bloqueio da tela.
- **Teste de rosto:** reconhecimento pela webcam, no estilo Face ID.

Dá para mudar a ilha de lugar: arraste ou escolha o lugar nos Ajustes.

## Telas

As imagens são da própria ilha, com músicas, nomes e mensagens inventados.

**Música tocando**

![Ilha pequena com a capa da música](docs/imagens/musica_pequena.png)
![Ilha aberta com a música e os controles](docs/imagens/musica.png)
![Playlists e próximas músicas do Spotify](docs/imagens/spotify.png)

**Mensagem do WhatsApp**

![Mensagem do WhatsApp na ilha](docs/imagens/whatsapp.png)

Clique no aviso para responder dali mesmo: escolha uma sugestão, fale ou escreva. Nada é enviado antes de você ver o texto e clicar em **Enviar**. Dentro de uma conversa, o que você digita é enviado com **Enter**.

![Sugestões de resposta na ilha](docs/imagens/responder.png)

A bolinha com a foto da pessoa abre as conversas. Elas têm só o que chegou nas notificações desde que a ilha foi aberta e o que você respondeu por ela, não o histórico inteiro do WhatsApp.

![Conversas do WhatsApp na ilha](docs/imagens/conversas.png)

Para sugerir, a ilha manda ao Claude, pela sua conta, o nome da conversa e as últimas mensagens que chegaram dela. Isso só acontece quando você abre o aviso.

**E-mail do Gmail**

![E-mail com sugestões de resposta](docs/imagens/email.png)

**Chamada do Discord**

![Pessoas e botões da chamada do Discord](docs/imagens/discord.png)

**Chat com a IA**

![Conversa por escrito na ilha](docs/imagens/chat.png)

**Resposta da IA**

![Resposta da IA na ilha](docs/imagens/voz.png)

**Resumo do dia e cores**

![Resumo do dia no chat](docs/imagens/resumo.png)
![Ilha na cor vinho](docs/imagens/cores.png)

**Bandeja de arquivos e copiados há pouco**

![Arquivos guardados na ilha](docs/imagens/bandeja.png)
![Lista do que foi copiado](docs/imagens/copiados.png)

**Capturar parte da tela**

![Pedaço da tela marcado, com as opções](docs/imagens/capturar.png)

**Agenda, Meu PC e cópias**

![Contagem regressiva na ilha pequena](docs/imagens/contagem.png)
![Próxima reunião com o botão Entrar](docs/imagens/agenda.png)
![Processador, memória, disco e aparelhos](docs/imagens/pc.png)
![Porcentagem de uma cópia de arquivos](docs/imagens/copiando.png)

**Botão •••**

![Todas as outras funções](docs/imagens/mais.png)

**Ajustes**

Clique com o botão direito na ilha. Cor, lugar na tela, botões, voz, foco, plugins, contas e ferramentas ficam no mesmo lugar.

![Tela de Ajustes, na página Aparência](docs/imagens/ajustes.png)

**Editar os botões**

Clique com o botão direito na ilha → **Botões**. Arraste para mudar a ordem e clique para tirar ou colocar. Cabem 6, além do **Falar**. Em **Adicionar programa** ou **Adicionar site**, crie os seus atalhos.

![Página de botões dos Ajustes](docs/imagens/editar.png)

**Sessões do Claude Code e Antigravity**

![Sessões do Claude na ilha](docs/imagens/sessoes.png)

## Conectar as contas

![Página de contas dos Ajustes](docs/imagens/contas.png)

A janela abre na primeira vez. Depois, use o botão direito na ilha → **Contas**. Conecte só o que quiser.

| Conta | Como conectar |
|---|---|
| **ChatGPT** (outra opção de IA) | Clique em **Instalar** ou **Entrar** e entre na sua conta do ChatGPT no navegador. Ele funciona pelo Codex, programa oficial da OpenAI, e usa o limite do seu plano. Depois, clique em **Usar**. |
| **Claude** (para falar com a IA) | Clique em **Instalar** ou **Entrar**. O navegador abre e você entra na sua própria conta. É preciso ter um plano que inclua o Claude Code. |
| **WhatsApp** | Clique em **Instalar** se faltar o aplicativo e leia o QR code com o celular. Se aparecer **Permitir**, ligue o acesso às notificações. Se aparecer **Ligar**, ligue os avisos do WhatsApp no Windows. |
| **Discord** | Clique em **Conectar** e siga os 3 passos da tela. Só é usado um número público, o *Application ID*. |
| **Agenda** | Cole o endereço iCal da sua agenda do Google ou Outlook. |
| **Spotify** | Clique em **Conectar** e siga os passos da tela. O Spotify pede uma conta Premium e que cada pessoa crie a própria conexão. Só é usado um código público, o *Client ID*. A permissão vale 180 dias; depois, é só conectar de novo. |
| **Gmail** | Digite seu e-mail e cole uma [senha de app](https://support.google.com/mail/answer/185833) do Google, de 16 letras. É preciso ter a verificação em duas etapas ligada. Contas de trabalho ou escola podem não permitir. Para desconectar, clique em **Trocar** e deixe o e-mail vazio. |

O Antigravity e as sessões do Claude Code aparecem sozinhos, se estiverem no PC.

## Criar um plugin

Um plugin é um arquivo Python pequeno. Clique com o botão direito na ilha → **Plugins** → **Abrir a pasta** e crie, por exemplo, `ola.py`:

```python
"""Dizer olá"""


def executar(ilha):
    ilha.avisar("Olá!", "Meu primeiro plugin")
```

A primeira linha é o nome que aparece na lista. O plugin pode usar:

| Função | O que faz |
|---|---|
| `ilha.avisar(titulo, texto)` | mostra um aviso |
| `ilha.mostrar(texto)` | escreve no chat |
| `ilha.falar(texto)` | fala em voz alta |
| `ilha.perguntar(texto)` | pergunta à IA em uso e devolve a resposta |
| `ilha.abrir(endereco)` | abre uma página no navegador |

**Cuidado:** um plugin pode fazer tudo o que você faz no PC, como ler e apagar arquivos. Só permita os de quem você confia. A ilha pede permissão na primeira vez e sempre que o arquivo mudar. A pasta de plugins é apagada quando você remove a ilha.

## Privacidade

- **Senhas:** a sua senha normal nunca passa pela ilha. O login acontece no próprio serviço.
- **Gmail:** usa uma senha de app, que dá acesso à sua caixa de e-mails. Ela é enviada só ao Google, e você pode apagá-la na sua conta quando quiser. O e-mail só vai para o Claude sugerir respostas quando você abre o aviso. Os de remetentes automáticos, como bancos e códigos, não vão.
- **Spotify:** a ilha pede para ver suas playlists, ver o que está tocando e controlar a música. Ela não altera as playlists.
- **Conexões do Discord, do Spotify, da agenda e do Gmail:** ficam criptografadas para o seu usuário do Windows.
- **Voz:** vira texto no seu PC. O áudio não é gravado nem enviado.
- **O que vai para a IA:** só recebe a IA que estiver **Em uso** nas Contas, Claude ou ChatGPT. Onde este guia diz Claude, vale para as duas. Vai o texto do pedido e, quando a IA precisa usar o computador, imagens da sua tela. Tudo vai pela sua própria conta. As conversas feitas pela ilha são apagadas do histórico do programa neste PC quando você começa outra.
- **WhatsApp:** a ilha lê a notificação do Windows e mostra na tela. Se você clicar nela, o nome da conversa e as últimas mensagens recebidas vão para o Claude sugerir respostas. A ilha não guarda essas mensagens nem as fotos em arquivo. A foto é baixada do servidor do WhatsApp, pelo endereço que vem na notificação.
- **Resumo do dia:** ao clicar nele, a agenda de hoje, as mensagens que a ilha viu nas últimas 24 horas e os e-mails não lidos vão para o Claude.
- **Texto selecionado:** só é copiado e enviado ao Claude quando você escolhe a ação.
- **Capturar parte da tela:** a imagem do pedaço marcado só vai para o Claude quando você escolhe **Copiar o texto**, **Explicar** ou **Traduzir**. Com o ChatGPT, a imagem fica em um arquivo temporário, apagado quando ele responde.
- **Copiados há pouco:** fica só na memória, some quando a ilha fecha e não é enviado a ninguém. O que os gerenciadores de senhas marcam como secreto não entra, mas uma senha copiada de um texto comum entra. Dá para desligar em **Ajustes → Ferramentas**.
- **Atualizações:** duas vezes por dia, a ilha pergunta ao GitHub qual é a última versão. Nada seu é enviado, e o instalador só é baixado quando você clica em **Atualizar**. Dá para desligar em **Ajustes → Sobre**.
- **Bandeja:** guarda só o endereço dos arquivos. Eles continuam onde estavam, e o que você arrasta para fora é uma cópia.
- **Atalho Ctrl + Windows:** só verifica se as teclas estão apertadas naquele instante. O que você digita não é lido nem guardado.

A IA pode errar. Quando ela usa o computador, o [DeskDive](https://github.com/lymvista/DeskDive) pede confirmação em ações delicadas e para se você mexer no mouse. Não use para compras, senhas ou dados de banco.

## Login do Windows com o rosto (avançado)

O código também tem o desbloqueio do Windows pelo rosto, mas o instalador acima **não** ativa essa parte. Ela exige administrador, compilar um componente em C++ e cuidado: um erro pode atrapalhar a entrada no Windows.

- Uma webcam comum é **menos segura** que o Windows Hello e pode ser enganada por uma foto ou vídeo de boa qualidade. Não use em PC com dados sensíveis.
- Mantenha sempre o PIN ou a senha funcionando.
- Peças: `cp/` (tela de bloqueio), `scripts/build_local.py` (monta o pacote), `faceid/demo.py` (cadastro) e `faceid/installer/` (instalar e remover).
- Comece pela [documentação do projeto original](docs/facehello/README.md).

## Para quem quer mexer no código

Sem o instalador com janela: baixe o código, extraia e rode `instalar.bat` (ou `desinstalar.bat`). O `Instalar-Ilha.exe` só abre esses mesmos scripts; para montar o seu, rode `instalador/criar.ps1`.

```powershell
uv venv --python 3.11
uv pip install -r requisitos/ilha.txt pytest
uv run --no-project python -m faceid.desktop
uv run --no-project python -m pytest tests/test_desktop_island.py tests/test_voice.py tests/test_speech.py tests/test_agents.py tests/test_discord.py tests/test_activities.py tests/test_contas.py
```

A voz precisa dos arquivos que o `instalar.bat` baixa. O código da ilha fica em `faceid/`: `desktop.py` é a ilha, `voice.py` a conversa, `contas.py` a janela de contas e `claude_code.py` as sessões. Ideias e correções são bem-vindas em *Issues* e *Pull requests*. Não envie senhas, tokens nem capturas de tela com dados pessoais.

## Licenças

O código usa a licença [Apache 2.0](LICENSE). Ele parte do [Windows-Face-Hello](https://github.com/everglow01/Windows-Face-Hello), de everglow01; as mudanças estão em [NOTICE](NOTICE).

O modelo de reconhecimento de rosto (InsightFace `buffalo_l`) permite **só uso não comercial**. Os outros componentes estão em [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

Este projeto não é ligado à Apple, Anthropic, WhatsApp, Discord, Google, Spotify ou Microsoft.

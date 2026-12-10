# Briefing: travadas de 0,1–1 s, memória direta e áudio no PS4 Slim

Data: 2026-12-05. Para a IA ou sessão que for instrumentar e corrigir a build diag. Base: logs 001–018, com o log 018 (3.8-diag) como referência.

## Objetivo e critério de sucesso

Eliminar as travadas de 0,1–1 s que provavelmente pausam o processo inteiro, o esgotamento de memória direta em sessões longas e o áudio abaixo do tempo real. Não é um problema de GPU, resolução ou AA, e nenhuma mudança deve ser justificada por esses três.

Critério de sucesso sugerido (a confirmar com o usuário): nenhuma travada ≥500 ms em pelo menos 8.000 quadros do protocolo abaixo e nenhuma falha de alocação em sessão de 40–60 min. Os limites de memória e áudio mais adiante são estimativas, não medições.

## Passo 0: instrumentar na build diag atual, antes de qualquer correção

1. Criar uma thread "heartbeat" que dorme 1 ms e registra qualquer intervalo de relógio ≥50 ms, com timestamp em ms.
   - Gravar em buffer em anel pré-alocado, sem `malloc` e sem lock compartilhado com o alocador, e descarregar só em momento seguro (troca de cena, fim da sessão ou thread de log separada). Escrever em arquivo ou fazer `printf` dentro da própria thread gera travada e contamina a medição.
   - Usar uma base de tempo única e monotônica para heartbeat, recorder, textura e mixer (o relógio do log ou o TSC já usado no projeto, com a conversão registrada), para poder alinhar os três.
   - Registrar a máscara de afinidade efetiva e o núcleo em que o heartbeat roda. Se ele dividir núcleo com o recorder ou o mixer, uma parada conjunta pode ser só disputa de CPU, e não causa de processo inteiro. Segundo o handoff de novembro, o `ApplyPs4AudioCoreLayout` reatribui a cada 10 s as threads registradas; decidir de forma explícita se o heartbeat entra nesse layout e anotar a decisão.
   - Não aplicar teto de eventos: o filtro de ≥50 ms é um limiar, não um orçamento (ver `AGENTS.md`).
2. Registrar deltas de `getrusage` (faltas de página menores e maiores, trocas de contexto voluntárias e involuntárias, tempo de usuário e de sistema) ao redor de: quadro do recorder >100 ms, captura de textura lenta e callback do mixer >100 ms. Usar a mesma base de tempo do heartbeat.
   - Antes de depender disso, confirmar se o SDK do Orbis oferece o delta por thread (`RUSAGE_THREAD` ou equivalente). Se só houver o valor do processo inteiro, a regra de decisão abaixo perde a capacidade de separar "só a thread parou" de "o processo parou". Nesse caso, usar o CPU por thread que a linha de hitch já registra e deixar o `getrusage` do processo só para faltas de página.
3. Cronometrar `sceKernelMap*`, `mmap`, `munmap`, `madvise` e o caminho lento do wrapper de `malloc` (>5 ms), com tamanho e quem chamou, além do tempo de espera e de posse do lock do alocador.
4. Registrar toda leitura de arquivo >20 ms (offset e tamanho), para confirmar ou descartar o HD.

### Regra de decisão

- Se o heartbeat também parar junto, a causa é de processo inteiro (alocador, VM ou SO).
- Se só a thread parar, usar o `getrusage`: muitas faltas de página indicam memória, e muitas trocas involuntárias indicam que a thread perdeu o núcleo.

## Passo 1: corrigir conforme o resultado

- Se for alocador ou VM: tirar alocação e mapeamento do caminho quente do recorder e da textura, com pools pré-alocados e arenas por thread. Manter a rota de resgate da memória flexível fora do caminho quente.
- Pré-criar e reaproveitar imagens e memória por formato e tamanho para evitar alocações no meio do quadro, e verificar o uso do `shader_cache_seed`.

## Passo 2: orçamento de memória

- Trocar o limite de textura (384 MB, `gta4_native_texture_memory_limit_mb`) por um orçamento sobre a memória direta total, com despejo quando o maior bloco livre cair de ~300 MB (valor sugerido, não medido). Segundo o handoff de novembro, `sceKernelAvailableDirectMemorySize` devolve o maior bloco livre, e não o total, e a linha `ps4 memory:` (a cada 300 quadros) já traz imagens, MB de textura e a extensão livre de memória direta. Confirmar no código atual antes de usar.
- Investigar por que o número de imagens fica congelado enquanto as alocações falham (vazamento ou fragmentação).
- Incluir um teste de sessão longa de 40–60 min e tratar qualquer falha de alocação como regressão.

## Passo 3: áudio

- Medir CPU do mixer contra tempo de relógio, para saber se ele é limitado por computação ou por falta de núcleo.
- Confirmar que o FFmpeg com asm x86 está ativo na build. O `ps4/ci-check-ffmpeg-asm.sh` só monta no host os objetos NASM e confere a configuração; ele não prova que esses objetos estão linkados e são escolhidos no EBOOT. Verificar os símbolos no `gta4.elf` da build e a detecção de CPU em tempo de execução. O Jaguar do PS4 Slim não tem AVX2 nem FMA3, e o handoff de novembro registra código ymm/BMI2 de bibliotecas com despacho em tempo de execução no binário; garantir que nenhum desses caminhos seja escolhido.
- Limitar vozes e decodificações XMA em cena densa.
- Testar A/B dar um segundo núcleo ao áudio.
- Meta sugerida: ≥1850 frames enviados por 10 s (estimativa, não medição).

## Protocolo de teste

Mesmo save e mesmo percurso, ≥8.000 quadros a partir do 1.800, com a build e o hash do perfil registrados. Reportar:

- p50, p95 e % de quadros >50 ms;
- número de travadas ≥100 ms e ≥500 ms, e travada máxima;
- frames de áudio por 10 s;
- mínimo de memória direta livre por terço da sessão;
- falhas de alocação.

Comparar contra o log 018 (`perf/results/slim-v3.8-diag/log018-rua.json`) como referência. Importar e comparar com `perf/ps4.py` e registrar o resultado em `perf/experimentos.md`, inclusive se o ganho for zero.

## Não fazer

- Mexer em resolução, FXAA ou reflexos.
- Culpar o HD sem dados de I/O.
- Chamar de ganho uma diferença de FPS em percurso não controlado.
- Remover os diagnósticos antes de medir a v3.9.

## Limites da análise

- As builds dos logs 001–010 não têm identificação, então só dá para comparar com segurança as builds 3.3 a 3.8-diag.
- A v3.9 e a v3.10 ainda não aparecem em nenhum log, e a correlação entre áudio e travadas é por janela de 10 s (exceto no quadro 3067).
- Os números de limite sugeridos para memória e áudio são estimativas, não medições.

## Restrições do repositório (de `AGENTS.md` e do handoff de novembro)

- Compilar com `--parallel 1` sempre que o renderer mudar: `graphics_system.cpp` é morto por falta de memória em `--parallel 2` neste host de 7 GB. Procurar `Killed|error:` no log e conferir que o hash do EBOOT mudou antes de empacotar (o `create-fself` já terminou com exit 0 deixando um EBOOT antigo).
- Empacotar só o EBOOT Orbis gerado pelo `create-fself`, nunca o ELF do host. Guardar o `gta4.elf` ao lado de cada PKG para simbolizar.
- Não consultar o FTP do console com frequência: no máximo a cada ~60 s, com um receptor de klog e um seguidor de trace por rodada.

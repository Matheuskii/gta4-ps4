# Pesquisa SUPREMO 2 — oportunidades adicionais, sem alteração do binário

## Evidência local
- SUPREMO permanece sem benchmark físico. Referência v3.21: 13,912 FPS produzidos; recorder CPU 59,56 ms nos intervalos ordinários e guest render 46,82 ms. São threads sobrepostas, não somar tempos. Mediana de ocupação do processo 5,89 núcleos.
- Auditoria isolada das chamadas diretas: ELF /tmp/gta4-supremo/pre-direct/gta4 vs /workspaces/ps4-work/slim-supremo/package-final/gta4.elf. Dos 38.061 símbolos guest comuns, dois mudaram de tamanho; 76 símbolos ordenados quentes: 330696 -> 331754 bytes. sub_8291FA80 4664 -> 4760 bytes, chamadas estáticas 66 -> 65; sub_8290B4F0 1594 -> 2556 bytes, chamadas estáticas 21 -> 18. Não é contagem dinâmica nem prova de desempenho; tamanho igual não prova código igual.
- Censo estático de código gerado: 12 db16cyc em quatro funções, 14907 sites indiretos, 171337 atribuições ctx.lr, 56699 chamadas enable/disable flush. Não são frequências dinâmicas.

## Referências
- https://github.com/iHaiDeeZ/ps4-kit/tree/e06a0151 : docs/gpu-thread-performance.md, docs/rexglue-ports.md, samples/kit-test. Patches RADV 0027 (2a268e79), 0028 (c60f4bac), 0032 (decf02eb).
- https://github.com/iHaiDeeZ/MP3-PS4/tree/b6ed8a61 : prioridades/afinidade, espera de áudio, seções críticas, array local WaitMultiple. RAGE, versão diferente; endereços e semântica não são transferíveis automaticamente.
- https://github.com/nebadasSwifty/masseffect-nx : docs/optimization-paths.md, docs/toolchain.md. Validação de registradores e volatile, exemplos de regressão de uploads assíncronos.
- Skate 3 PS4: https://github.com/OnlyMoisties/skate3-ps4 : backoff de jobs/espera GPU e registro de waiters.

## Candidatos
P0 RADV: 0028/0032 não se aplicam diretamente à revisão pinada. radv_bind_graphics_pipeline ainda percorre estágios. Auditar identidade real dos shaders, invalidadores, meta, secondary, layout, vertex input e prolog/epilog. Medir transições elegíveis, testar PM4 e correção antes do PKG. 0027 dry-run passou; enum privado também precisa tratar primitive restart. GTA já mantém cache de índices convertidos e CPU usa índices em fan/quad/reorder/restart/sanitize: caminho endian GPU somente para draws elegíveis, fallback e chave de cache por endian.
P0 Esperas: registro por handle de WaitMultiple já implementado; ps4_timed_multiwait_events=true. Ainda há vetor heap em xboxkrnl_threading.cpp (978/1004); array local 64 com fallback e teste de ownership/APC. EnterCs já lê antes do CAS e usa pause, mas pode avaliar CAS rápido/atômicas inline preservando alinhamento, recursão e memória. Prioridades Linux/SCHED_FIFO já causaram starvation; não reintroduzir. Analisar dependência áudio/guest e sinais de threads ready vs blocked.
P0 db16cyc: builder system.cpp:58 é no-op. sub_82A4EDC8 (2 polls), sub_82193D80 (poll cronometrado), sub_82191360 (barreira mixer já possui hook opcional), sub_82A41320 (8 instruções adjacentes). Confirmar contexto de locks/interrupções/semântica antes de backoff seletivo.
P1 codegen: medir asm/llvm-mca-19 btver2 em funções quentes; preservar ABI/LR/volatile; differential tests de estado e memória, comparar baseline com cada transformação. Não usar contagem estática como FPS.
P1 renderer: Cemu/Crema mostra que offload pode reduzir custo por draw mas piorar FPS quando CPU saturada. Medir critical path e ocupação antes de paralelizar; não presumir núcleos livres. Gears-NX occlusion queries assíncronas reduziram draws em outro motor; auditar comportamento RAGE, não remover prepass/culling. Sem acesso ao console, nenhuma comprovação de FPS/qualidade.
P2 PGO real: perfil de carga real e runtime LLVM compatível, somente depois da validação. Não confundir ELF rearranjado com PGO.

## Status
Somente pesquisa, nenhum patch aplicado ao código ou ao PKG. Preservar SUPREMO como candidato de referência.

# PKG DOS DEUSES — revisão sequencial do plano mestre

Base: SUPREMO; objetivo >=20 FPS produzidos sustentados, qualidade de v3.15. Sem console disponível. Aceito = candidato com verificação de host/compilação, não ganho de FPS comprovado. Cada item abaixo foi ponderado; pendências não são implementações.

| ID | Decisão | Fundamentação e próximo critério |
|---|---|---|
| F01 | Aceito host | Manifesto, hashes, backups, P0 independente e 34 testes; benchmark físico pendente. |
| F02 | Parcial | Censo de comandos montados e tamanhos lógicos opt-in, não tráfego real de memória nem censo completo do produtor. |
| F03 | Mantido | GPU-envelope e VA existentes; não inferir GPU ociosa sem timestamps válidos. |
| R01 | Parcial experimental OFF | Mesa original reproduzido byte-exato com clang18.1.3; prefetch GFX7 VS/FS idênticos apenas, sem omitir emissão/bind. Patch completo 0028/0032 exige prova de invalidadores e PM4. |
| R02 | Mantido experimental OFF | Index skip do SUPREMO; falta replay e lifetime por comando, não expandir. |
| R03 | Adiado | Layout imutável exige ownership por frame e replay gráfico. |
| R04 | Mantido | Constantes 2MiB, prefixos e pool existentes; sem remover lock/delta sem prova. |
| R05 | Parcial aceito | Reusa cardinalidade única de packed aliases, elimina reserve de indexed draws paginados; offload completo depende de ocupação. |
| J01 | Aceito host | Até 64 objetos sem heap para coleta; refs tipadas mantidas até wait/APC, overflow preservado. Teste ASan/UBSan de ownership e contagem. |
| J02 | Aceito host | CAS rápido PS4 antes do spin, sem alterar contended path/recursão/ordem; modelo 400k aquisições, não simulação do kernel completo. |
| J03 | Adiado | 12 sites db16cyc não provam espera dispensável; não alterar backoff ou clocks sem callgraph/medição. |
| J04 | Adiado | Áudio/mixer mantidos, espera do MP3 não prova mesma dependência RAGE. |
| J05 | Adiado | Afinidade e prioridades precisam de medição; não repetir starvation SCHED_FIFO. |
| G01 | Aceito host | Harness diferencial da função real sub_82866D90, 20 mil casos; ctx/memória/MXCSR idênticos, ambos sites e seis retornos exercitados. |
| G02 | Parcial aceito | Dois checks de flush dominados removidos só em sub_82866D90; fallback por macro, ELF real -64 bytes. Restante codegen inalterado. |
| G03 | Mantido/verificado | 75 chamadas diretas SUPREMO; weak aliases e hashes no ELF final verificados. Sem promoção indireta nova. |
| G04 | Mantido | CRT/SSE2/biquad etc existentes; sem novos hotspots comprovados. |
| G05 | Adiado | Não retirar volatile, guard, stack/LR nem assumir memória read-only. |
| R06 | Adiado | CPU index cache e fan/quad/restart/sanitize ainda exigem endian conhecido; sem prova dos consumers. |
| R07 | Adiado | Não identificado caminho de query guest equivalente a Gears; água diagnóstica local já teve falso oculto; não omitir draws. |
| R08 | Mantido | Cache exato de estado/descritores existente; sem agrupar estado não equivalente. |
| M01 | Mantido | VA lifetime/live-map/retry preservados; perfis HDR e image pool isolados. |
| I01 | Mantido | Cache 64 MiB, detile, streaming stock; sem mudar pop-in nem I/O lifetime. |
| I02 | Mantido | Persistência e demanda exata; sem ocultar draws pendentes. |
| G06 | Bloqueado | LLVM19 Linux profile runtime encontrado, Orbis compatível não demonstrado; sem profraw físico, PGO vazio. |
| G07 | Mantido | O3, btver2, no AVX, strict FP, ordem guest existentes; sem flags globais inseguras. |
| R09 | Experimental OFF | Perfis independentes signatures-only/depth-only adicionados; falta headroom CPU e replay/medição. |
| R10 | Experimental OFF | MDI audit antes de execução; GFX6/7 secondary IB2 requer cuidado. |
| M02 | Adiado | Trocar heap global exige compatibilidade libc/libkernel, TLS e cross-thread ownership. |
| V01 | Adiado | Sem prova de single queue/retire; cap host/guest30, medir produção não display. |
| D01 | Mantido | Gates SDL, I/O clock, recorder TLS do SUPREMO; censo opt-in. |
| X01 | Rejeitado | Sem remoções globais de volatile/LR/fences, nem degradação visual. |
| X02 | Rejeitado | Sem reativar prewarm/vertex runs improdutivos por padrão. |

## Checkpoints
- P0: out/slim-deuses-p0, pacote independente verificado, J01/J02/R05 + F02 e R01 parcial.
- P1: G01/G02 aprovados no host e linkados; comparação com P0 preservada.
- P2: preflight PGO e perfis experimentais separados; nenhuma transformação arriscada ativada no principal.
- Sem commit/push. P0/P1/P2 não estão integralmente implementados; as decisões limitam esta build ao que foi validado sem console.
- Diffs, logs, fontes de testes e ELF em /workspaces/ps4-work/slim-deuses. G02 é patch manual sobre código gerado; reaplicar somente se body original conferir.

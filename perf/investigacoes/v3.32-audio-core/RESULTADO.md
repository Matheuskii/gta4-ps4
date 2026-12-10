# v3.32-audio-core — isolamento explícito
Base: v3.31 código, perfil audio-lab controle (cap host 30, jogo 30, diag off, DSP/XMA experimental off). Mudança única de política, opt-in/init-only ps4_audio_reserve_mix_core=false por default, true no TOML principal. Sem alterar prioridades, PCM, créditos, buffer 24, locks, XMA inline, FFmpeg original, renderer/RADV, qualidade, streaming. Versões anteriores intactas. Não há alegação de solução física antes do teste.

## Evidência histórica
Todas as janelas completas de áudio dentro do benchmark (descarta primeira janela que cruza início); CPU/block aproxima mix_cpu_us/submitted, não custo individual, CPU de helpers não incluída. Tabela:
versão | windows | mixCPU% núcleo | CPU ms/bloco | blocos/s | silêncio benchmark
3.15 | 67 | 81.33 | 4.968 | 163.71 | 83.0/681s
3.16-01 parcial | 57 | 77.81 | 5.135 | 151.52 | sem fim
3.16-02 parcial | 15 | 80.22 | 5.145 | 155.92 | sem fim
3.17 parcial | 93 | 79.43 | 5.063 | 156.87 | sem fim
3.18 CPU | 45 | 75.32 | 4.980 | 151.23 | 83.0/466s
3.18 HDR | 57 | 77.74 | 4.933 | 157.58 | 88.6/580s
3.21 | 189 | 72.24 | 4.932 | 146.49 | 396.3/1917s
DOS DEUSES | 35 | 78.64 | 4.979 | 157.96 | 53.5/361s
AUDIO LAB | 54 | 72.75 | 5.232 | 139.05 | 135.9/553s
3.12 principal/short-prefetch/stream-stock sem benchmark formal; janelas present>=1800 dão 164.0,108.4,114.0 blocos/s e 2.97,6.46,6.29 CPU ms/bloco; configurações e workload diferentes, não conclusão causal.
Último RADV log radv-v3.22-1796851831.log é do AUDIO LAB (mesmos frames 1342->9600, 553.422s, nome legado). 111 janelas entre marcadores, incluem bordas, 556.469s acumulados; média ponderada 5.806 núcleos, mediana 5.85, máximo 6.27; espera GPU medida 0ms nesta categoria NÃO prova GPU ociosa. Não somar CPU de threads ou extrapolar FPS. Mixer a 187.5 blocos/s * 5.232ms ≈98.1% de um núcleo, quase sem folga; alvo analítico 4.3ms (~80.6% de um núcleo), não promessa.
## Correlação fonte
- Arquivo ps5_diag.cpp de before v3.17 comparado ao atual: diferença principal do histórico é persistência de crash, a política de áudio permaneceu. As versões 3.16–3.22 alteraram majoritariamente renderer, alocador/VA, pipeline, constantes, não código XMA direto. Correlação com perda de throughput não prova regressão de um patch.
- Callback RAGE espera evento em LR 82191178; mixer ocioso LR 82190A28; não são loops descartáveis. Não remover dependência de main ou barreira sem rastreio.
- ApplyPs4AudioCoreLayout() só move threads cadastradas; callback mask 0x30 permite core 4 e 5, mixer 0x20. Pool XMA Run() e Ps5AudioDriver::OutputThread() criadas com std::thread, sem RegisterThread, fora da política de layout. Isso permite competição pelo núcleo reservado, não prova que efetivamente ocuparam core5. Nova CVar exclui core do mixer da máscara callback e registra pool e output como não-audio (preserva outras máscaras). Na configuração normal callback fica core4 (0x10), mixer core5, pool e output demais CPUs (0x5f). Monitor aplica a cada ciclo existente, não é isolamento instantâneo, nem garantia contra outras threads não cadastradas/OS. UnregisterThread na saída do sink. Nenhuma mudança em prioridades. Log PS4 audio isolation mostra requested/actual/read-result; confirmar máscaras reais.
- Pool já 97.58% hits (39032/40000); v3.23 MDCT reduz criação 75.25% no host, ainda não medida física; teste separado. Retire-batch reduz apenas alocações de ponteiros, não custo do codec. XMA async anteriormente sem ganho, inline mantido. Reverb nativo falhou equivalência, não ativar. SSE limitador aprovado kernel host, ainda não testado com áudio real. Aumentar buffer não corrige déficit sustentado. Não promover nenhum experimento com base em microbenchmark.
- v3.31 cap host 0 não foi testado no material recebido; não atribuir regressão a ele. Neste PKG cap 30 para comparação com último log.
## Validação e protocolo
6/6 Orbis, 39 testes Python, 56448 combinações de máscaras ASan/UBSan (CPU disponível, sem sobreposição com mixer, fallback), 28 checks PKG, 29 entradas game-free. Sem teste físico. Controle e principal diferem somente flag/log. Perfis core-diag/peak-sse separados; core-diag liga diagnóstico de áudio e isolamento para análise, peak-sse liga só DSP. v3.23 MDCT permanece PKG independente. Testar principal e controle, mesma rota/save/cache, L3+R3 >=210s, ideal 3 alternadas. Verificar logs de máscara, blocos/s, silêncio, gaps/min, p95, FPS produzido e qualidade sonora. Se core4 ficar saturado ou áudio piorar, voltar controle. Se o isolamento não bastar, perfil core-diag para determinar estágio quente, depois candidato MDCT e DSP. Não alterar todas flags juntas. Sem commit/push.

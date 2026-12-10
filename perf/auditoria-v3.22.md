# Auditoria de throughput PS4 Slim — v3.22 (2026-12-07)

## Decisão
Não publicar nova versão sem ganho medido no console. Manter o PKG v3.22 e seu TOML principal, referência visual v3.15. O trabalho no source nesta rodada é candidato isolado; não representa o binário v3.22 já empacotado. Não usar FPS de apresentação como throughput. Sem console conectado ao Codespace; não há benchmark físico novo.

## Evidência
- v3.21: benchmark frames 1161–27831, 26670 quadros em 1917 s = 13.912 FPS; 57246 apresentações; histórico perdido 0; 2332 intervalos >100 ms, 4 >300 ms. 64 intervalos de checkpoints (aprox. 30s), só 6 >=20 FPS, todos nos primeiros 210s; mínimo 9.57, máximo 26.13. Percurso não controlado; sem afirmar que os trechos iniciais são avenidas.
- CPU ordinária (janelas end-frame>=1536, intervalos <=100ms): recorder 59.56 ms CPU / 63.77 ms parede; guest-render 46.82 / 68.08 ms. Threads sobrepostas; não somar. Para 20 FPS, recorder precisa cair pelo menos ~9.56ms de CPU por quadro ordinário, antes de considerar sincronização.
- v3.18 CPU profile: 152 janelas >=1500 draws, 8878 frames, média 2364 draws; 83.86ms recorder instrumentado: draw18.89, loop18.66, prepare16.78, bind16.56, pipeline3.48, demais9.49. Quatro primeiras fases 84.5%. Não transportar esses tempos diretamente para v3.22.
- Amostras v3.18 simbolizadas com ELF de SHA confirmado: memcpy/memcmp, WriteWorkerRingConstants, NativeSnapshotResource::do_allocate, CaptureCompleteConstantSnapshot, PrepareFrameTextures, BindCommonDrawState, RecordNativeFrame, ac_drm_va_range_alloc, orbis_bo_va_op. Amostras de syscall/espera não são CPU ativa.
- RADV v3.21: 394 BUDGET windows, processo mediana 5.89 cores, espera reportada de apresentação total 5ms. GPU não demonstrada ociosa; não há timestamps representativos dos passes. Métricas do driver por display não são por quadro produzido.
- Flight JSONL/guest trace/stream CSV antigos sem identidade de execução alinhada à v3.21; não atribuir seus eventos ao benchmark atual.
- v3.21 prewarm: 176656 tentativas, 0 jobs; vertex binding: 5345 chamadas poupadas de 38938926 (~0.014%). TOML v3.22 já desliga ambos; defaults C++ ainda ativavam. Nenhum ganho novo atribuível ao alinhamento dos defaults com TOML atual.
- v3.19/20 driver index/lifetime/live-map: manter estabilidade; nenhuma prova A/B isolada de throughput. v3.21 5 falhas VA, não zero. HDR 16 FPS vs CPU suballoc 13.9 em percursos não equivalentes: testar individualmente.
- Forks: ronansonir 9466822 (renderer), 08f9b35 (FFmpeg); CaptainTucker 3c4024d (mixer); Intar e8012d8 (native CRT/pool). Já integrados em v3.15; sem reimportar cegamente. Upstream plastikman, PGO YoavAharon (166dec94/c49e8e02), Khronos multithread command buffers/descriptor management/barriers, LLVM BtVer2. Release já usa -march=btver2 -mno-avx -O3.
- Mesa pin 1a59cc147b54e3970814b37313e2f27357672e9d, radv_cmd_buffer.c:10216–10219: GFX6/7 indirect draw in secondary IB2 requires workaround. Primary MDI not categorically forbidden; prove candidates, order, instance count, resource lifetimes, secondary flattening before combining. No experimental feature counts as improvement.

## Alterações nesta rodada
- graphics_system.cpp: bypass de TLS por draw no diagnóstico recorder split inativo; guarda atômica relaxed, escopos inativos não consultam prior_ TLS, não leem TSC a cada BeginFrame inativo. Preserve diagnóstico quando ativo. Defaults binding batching false / prewarm 0. Não altera shaders, LOD, resolução, sombras, população ou streaming. Sem FPS medido; não é refatoração arquitetural.
- perf/sustained.py e test_sustained.py: gate producer-ring, rejeita perda de histórico, checkpoints ausentes, contagem final inconsistente, sessões incompletas. Usa limites conservadores pelo arredondamento temporal; pass exige média e cada checkpoint completo (e cauda >=10s) acima da meta; não prova todo intervalo móvel ou qualidade visual. Fixture com checkpoints transcritos da v3.21: fail, 13.912 FPS, mínimo 9.567, 6/64 >=20.
- perf: 32 testes Python passam. PKG e TOML v3.22 SHA256SUMS passam; perfis A/B TOML válidos e diferenças limitadas aos campos nomeados.
- Perfis em out/slim-v3.22-cpu/testes/: hdr-pool-audit (apenas HDR pool), image-pool-control (apenas desliga pool CPU), present15-control (host cap 15 só para diagnóstico do custo de repetição; não candidato final), gpu-envelope-audit (captura esparsa desde boot, sem CPU/pass detalhado; instrumentada, não benchmark de aprovação). Além de log_file. Nunca executar todos juntos.

## Experimento necessário antes de refatorar
1. Mesmo save, rota de avenida movimentada, câmera/horário/clima quando possível, cache aquecido. L3+R3 ao entrar na rota, repetir 3x por perfil, 210s ou mais. Guardar logs e vídeo, repetir v3.15 quando necessário para validar imagem. Use baseline v3.22 original primeiro.
2. python3 perf/sustained.py LOG --target 20 --minimum-seconds 180. PASS não certifica a rota: ela precisa ser documentada manualmente. Aprovado só quando três repetições e qualidade visual confirmadas. Não confundir host cap 15 com FPS produzido.
3. GPU-envelope: carregar save e dirigir sem demorar em menus por cerca de 5400 quadros (amostra a cada 30, 180 amostras). Inspecionar somente amostras durante gameplay; startup não representativo. Se não houver timestamp válido, não inferir GPU livre. Instrumentação pode alterar coalescing.
4. Constantes-control e image-pool-control isolados; avaliar CPU/frame e VA, não só média. HDR separado. Host15-control opcional para diagnosticar composição duplicada; restaurar cap 30.
5. Arquitetura prioritária: reduzir cópias e ownership de snapshots/constantes usando versões imutáveis, transporte apenas de ranges dirty comprovados, preservando full semantic capture e fallback; medir bytes copiados e tempo por estágio. Depois preparar grupos independentes por worker e gravar em paralelo com command/descriptor pool independentes, ordem e fences intactos. Usar contadores de ocupação/espera e não assumir núcleo livre. MDI apenas após modo audit e validação da restrição RADV. PGO real depois do perfil nativo. Não reduzir qualidade visual para mascarar CPU.

## Limitações
Sem hardware remoto, sem possibilidade de validar FPS ou qualidade gráfica da nova alteração. Worktree já continha alterações locais, preservadas. Espaço /workspaces ~307 MiB; compilação isolada com comando Orbis do Ninja e destino /tmp, sem sobrescrever objetos ou PKG original. Não houve commit/push.

Compilação isolada Orbis concluída: exit 0 (171 s), 65 warnings, sem erros. Objeto ELF x86-64 em /tmp/gta4-v322-audit-graphics.obj; log /tmp/gta4-v322-audit-compile.log; diff isolado /tmp/gta4-v322-audit-source.patch. Não foi linkado nem empacotado.

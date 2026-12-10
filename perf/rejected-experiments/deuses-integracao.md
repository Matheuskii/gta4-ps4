# PKG DOS DEUSES — candidato integrado PS4 Slim
Base: SUPREMO. Não é milestone de FPS medido. P0 parcial e P1 seletivo aprovados no host e em builds Orbis; P2 revisado, sem ativar caminhos não demonstrados.

## Alterações efetivas
- J01: WaitMultiple (dois entry points) sem heap na coleta de até 64 referências, preserva owners/APC e fallback.
- J02: CAS rápido PS4 para critical section livre; mantém contended path.
- R05: evita reconstruir conjunto de packed aliases já deduplicado pelo assembler e reserve inútil de draw vector no backend paginado.
- F02: censo opt-in de comandos montados/tamanhos lógicos; não medição de bytes físicos.
- R01: objeto RADV reconstruído byte-exato com Clang18.1.3 (219 seções); candidato GFX7 reduz apenas novos hints de prefetch de shaders VS/FS idênticos. OFF no principal; sem omitir bind/emissão. Driver VA/lifetime preservado.
- G01/G02: 20 mil casos diferenciais em sub_82866D90, context/memória/MXCSR iguais, ambos sites/seis retornos exercitados. Dois checks flush dominados removidos só nessa função, com fallback compile-time; símbolo Orbis 1493 ->1429 bytes. Host não prova FPS.
- 75 direct calls SUPREMO verificadas no ELF final. Nenhuma alteração visual, streaming, população, áudio principal, flags globais FP.
- P2: PGO não aplicado; LLVM19 profile archives Linux não são runtime Orbis demonstrado. Parallel signatures/depth perfis separados e OFF no principal. MDI também OFF.

## Validação
34 testes Python, testes host J01/J02 e R05 (modelos) e G01 diferencial. Builds P0 7/7, P1 2/2 exit 0 (warnings preexistentes/da unidade gerada, sem erro). PkgTool 28 OK, zero FAIL, 29 entradas sem jogo. 18 TOMLs validados (principal + 17 diagnósticos); principal difere do SUPREMO só no log e chave prefetch false. SHA256SUMS local. SUPREMO/P0 mantidos.
Decisões completas em DECISOES.md; detalhes, diffs e ELF em /workspaces/ps4-work/slim-deuses. Sem commit/push; geração futura exige reavaliar patch manual G02. Não houve teste em PS4.

## Instalar e medir
Instalar GTA4.pkg e copiar native.toml principal para /data/LibertyRecomp/native.toml; preservar game data/shader cache. L3+R3, mesma rota/save, cache aquecido, >=210s, três sessões; log /data/LibertyRecomp/logs/teste-deuses.log. python3 perf/sustained.py LOG --target 20 --minimum-seconds 180. Validar imagem/áudio/hitches/clock, não display FPS. Primeiro principal, depois P0/SUPREMO e perfis isolados se necessário; nunca combinar experimentos para inferir causalidade.

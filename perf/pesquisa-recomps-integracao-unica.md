# Pesquisa externa — estratégia de integração única pós-v3.33 (09/12/2026)
Preferência do usuário: não criar novos perfis/TOMLs para testes manuais; selecionar e validar mudanças no host e entregar um único PKG + native.toml quando houver integração substancial. Não confundir validação host com FPS físico. Preservar v3.15 visual e proteção de lifetime; não acumular otimizações de baixo retorno.

## Referência nova prioritária
CrownParkComputing/rexglue-vmx (rru-fixes), documentação https://github.com/CrownParkComputing/Xbox360-Native-Ports/blob/main/docs/REXGLUE_FORK_CHANGES.md . Midnight Club LA e Split/Second, medições do autor em outras plataformas, não extrapoláveis ao Slim.
- Stable binding: comparação direta antes de hash, epochs por slot. Pipeline state key somente campos realmente consumidos; cache por material e residência exata de vértices. Adaptar conceitos ao renderer GTA nativo, não transplantar PM4. GTA já tem cache de bindings, offsets UBO dinâmicos, coalescing de ranges e cache de pipeline; comparar custo real dos caminhos existentes.
- WaitMultiple bloqueante, 2.49->1.95 núcleos no Split/Second. GTA já tem registro por handle e CV, timed_multiwait_events=true. Investigar fallback e demais espera/spin; não reimportar mecanismo igual. db16cyc yield reduziu CPU sem FPS no MCLA; não mudar globalmente.
- Callback áudio 187.5Hz com crédito/backpressure resolveu repetição em Hydro Thunder; GTA tem déficit de produção sustentado e não basta pacing. Bypass nativo de XMA nesse fork falhou por perda de estado de voz; rejeitar. Comparar correções de starvation/offset/loop/zero-progress com xma_context.cpp.
- NÃO importar hot pages que ocultam writes intra-frame nem clear_memory_page_state=false com corrupção documentada.
## Upstream ReXGlue
https://github.com/rexglue/rexglue-sdk/releases : v0.13.0, 04/12/2026, correção c170d3f/#707 XMASetLoopData. Confirmado no nosso xboxkrnl_audio_xma.cpp:194, assinatura ainda ppc_ptr_t<XMA_CONTEXT_DATA> em vez de XMA_LOOP_DATA (12 bytes, campos BE). Export presente no ELF v3.33; não prova chamada pelo GTA. PR diff não acessível pelo web; verificar patch/teste e call sites antes de portar. Investigar também correções de sincronização seletivamente, sem migrar SDK inteiro.
## MGR PS4
https://github.com/iHaiDeeZ/MGR-PS4/blob/main/docs/DEVELOPMENT.md : FMA em software tomava 1/3 de uma thread de áudio no perfil inicial; GTA já usa REX_FMA no gta4_init.h (multiply/add). MGR usa sceAudioOut float estéreo, 256 amostras; GTA S16 estéreo. Avaliar custo real de conversão, ABI e equivalência, não supor ganho. Passes de codegen seletivos/PPC seguem prioridade, sem remoções globais.
## Verificação local
NASM já instalado e FFmpeg CMake inclui fft.asm, imdct36.asm, float_dsp.asm etc.; ELF v3.33 contém ff_fft_calc_sse, ff_imdct_half_sse/avx e outros. Não repetir enablement de Ronansonir; presença de símbolo não prova seleção em runtime. MDCT v3.23 já candidata separada. Priorizar custo de decode por contexto, correção XMA e redução de overhead do renderer.
Sem novo código, compilação, perfil ou PKG nesta rodada. Próxima integração deve ser única, com teste diferencial em host e documentação de alterações. 

# Desempenho no PS4 Slim

Use Python 3.11 ou superior. Para comparar sessões basta o log do jogo. O perfil Slim distribuído deixa o sampler de CPU desligado e mantém os contadores de frame, espera e captura disponíveis para o primeiro teste da v3.8.

## Importar e comparar

Depois de fechar o jogo, copie o log. A partir da raiz do repositório, substitua o caminho abaixo pelo arquivo que você recebeu.

```sh
python3 perf/ps4.py import "/caminho/Liberty Recompiled_017.log" \
  --session rua-01 --from-frame 1800 --to-frame 7200
python3 perf/ps4.py compare perf/results/slim-v3.7/log016-rua.json \
  perf/results/slim-v3.8/rua-01.json
```

O importador identifica a build pela linha de inicialização e imprime o caminho do resultado. Para uma rota conhecida, acrescente por exemplo `--route docas-roman`. Use `--cache warm` ou `--cache cold` apenas quando souber o estado do cache. Para registrar o perfil, passe `--profile /caminho/native.toml` com a cópia usada no console. Se a sessão for curta, use a faixa disponível e observe os quadros efetivamente comparados. Sem faixa, a inicialização entra na análise. Resultados diferentes exigem nomes distintos de sessão. Uma reimportação idêntica pode ser repetida.

**FTP opcional.** No PC que alcança o console, o comando abaixo lê um arquivo e salva uma cópia local. Ajuste host, porta e caminho para o servidor FTP usado. Para login com senha, acrescente `--user NOME` e responda ao prompt. Depois execute a importação normal.

```sh
python3 perf/ps4.py fetch IP_DO_PS4 "/caminho/no/console/Liberty Recompiled_017.log" sessao.log --port 2121
```

## Como ler os resultados

- **FPS sustentado.** Diferença de quadros enviados dividida pelo tempo entre a primeira e a última marca periódica de memória dentro do recorte. Confira os dois extremos impressos pelo comparador.
- **FPS das janelas de pacing.** O relatório também estima a taxa das janelas completas dividindo os quadros pela soma das durações deduzidas do FPS arredondado de cada janela. Essa estimativa continua disponível quando há menos de duas marcas de memória.
- **Distribuição.** As janelas são selecionadas pelo quadro em que terminam. A primeira janela pode incluir quadros anteriores ao início indicado. A trilha `legacy` usa até 256 amostras a cada 300 quadros. A trilha `pacing` usa janelas de 256 quadros e traz os dois limiares. As duas trilhas se sobrepõem e são apresentadas separadamente. Os p50 e p95 exibidos são medianas dos percentis de janela. Os limiares são contagens estritamente acima de 50 ou 100 ms por mil quadros amostrados. `n/d` indica dado ausente.
- **CPU e esperas.** O relatório calcula o tempo médio de CPU por thread para quadros de até 100 ms e acima de 100 ms, usando as somas e contagens de cada grupo. As esperas periódicas usam o fim da janela de tempo e listam os principais locais publicados por thread. Eventos individuais de travada têm limitação de frequência. Na v3.8, o produtor do semáforo e a conversão usam o último quadro conhecido quando disponível, pois o diagnóstico pode chegar depois. Contadores do guest e do gravador podem se sobrepor.
- **Áudio.** As linhas `ps4 audio window` informam falhas e blocos de silêncio por janela de 10 s, maior sequência de silêncio e pior callback do mixer. O recorte usa o contador de apresentações no fim da janela. Janelas sem falhas entram na média. Os JSONs históricos 015 e 016 foram gerados antes dessa leitura de áudio.
- **Perfis.** O comparador imprime diferenças de chaves do TOML e dos campos registrados no início da execução. O importador compara o TOML fornecido com o distribuído quando há manifesto e destaca divergências entre o log e o perfil esperado. Algumas chaves, como o intervalo de sombras, só podem ser confirmadas pela cópia do TOML efetivamente usada.

## Identidade e amostras de CPU

No Codespace, o pacote e o perfil que correspondem ao manifesto da v3.8 ficam em `out/slim-v3.8/GTA4.pkg` e `out/slim-v3.8/native.toml`. O comando `(cd out/slim-v3.8 && sha256sum -c SHA256SUMS)` verifica os dois arquivos. Para a primeira volta, use o perfil distribuído, mantenha o sampler desligado e anote o ponto de partida e o estado do cache. Ao importar, passe o TOML copiado do console.

O manifesto em `perf/builds/` associa uma build aos hashes do PKG, do EBOOT, do ELF com símbolos e do perfil distribuído. Para criar a identidade de outra build, use artefatos da mesma pasta de empacotamento validada. Guarde o ELF fora do Git.

```sh
python3 perf/symbols.py manifest slim-vX --pkg /build/out/GTA4.pkg \
  --eboot /build/stage/eboot.bin --elf /build/gta4.elf --profile /build/native.toml
```

As ferramentas de símbolos usam GNU `nm` e `readelf` no Linux. Para uma sessão separada com `ps4_cpu_sampler = true`, no Codespace:

```sh
python3 perf/symbols.py rank sessao.log --manifest perf/builds/slim-v3.8.json \
  --elf /workspaces/ps4-work/slim-v3.8/package-final/gta4.elf
```

A análise exige SHA-256 do ELF correspondente ao manifesto e nome da build correspondente ao log. A linha de inicialização atual informa o nome da build. Reutilizar esse nome para outro binário torna a identificação da execução ambígua. O sampler emite blocos de 64 bytes relativos a `rex::ps5diag::NowMs()`, filtra amostras raras e limita as threads publicadas. O ranking separa execução no jogo e chamadas a bibliotecas por thread. Blocos que atravessam símbolos ficam sem atribuição única.

## Investigar uma travada

A variante `slim-v3.8-diag` em `out/slim-v3.8-diag/` usa os mesmos valores de perfil da v3.8. Ao iniciar, confira no log o nome da variante e as chaves `pacing`, `cpu-sampler`, `capture-split`, `texture-stall`, `semaphore-history` e `shadow-interval`. O perfil distribuído usa pacing ligado e sampler e capture split desligados.

```sh
python3 perf/ps4.py diagnose "Liberty Recompiled_017.log" --from-frame 1800 --to-frame 7200 --top 5
```

Para um JSON de sessão já importado, use o mesmo comando com o caminho do JSON e omita a faixa. O relatório lista as maiores travadas publicadas e os locais em que uma única espera no kernel ocupou pelo menos metade do intervalo do quadro. Logs antigos mostram os campos disponíveis.

- **Thread do jogo.** A linha de hitch traz três intervalos anteriores, em ordem cronológica, e a CPU da thread entre apresentações consecutivas. A leitura de CPU usa os pontos de amostragem da thread, próximos da apresentação. Uma troca de thread ou falha do relógio pode deixar o campo indisponível.
- **Gravador.** `recorder-frame` identifica o último trabalho concluído no momento da observação. O relatório também procura um evento do próprio quadro pelo ID, inclusive quando ele aparece depois no arquivo. Um trabalho acima de 100 ms pode emitir `ps4 recorder stall` com tempo decorrido, CPU da thread, espera do limitador e variação dos contadores globais de espera por cerca de GPU e imagem de saída. Intervalos podem se sobrepor. A emissão permite um evento por segundo e registra também todos os trabalhos de pelo menos 500 ms. `skipped` conta os trabalhos lentos suprimidos desde o evento anterior.
- **Áudio.** Um hitch entre dois relatórios de áudio com distância de 8 a 12 segundos mostra as falhas, os blocos de silêncio e o pico do mixer naquela janela. A associação usa o relógio do log porque os contadores de quadro dos dois subsistemas têm origens diferentes. Uma janela de áudio cobre vários quadros.
- **Texturas e semáforos.** O relatório mostra os eventos marcados com a última apresentação observada igual ao ID da travada ou ao imediatamente anterior. Proximidade indica o que investigar. Uma liberação de semáforo pode ser publicada com atraso, e a conversão pode ocorrer em paralelo.
- **Comparação.** As contagens das janelas de pacing continuam sendo a referência para a frequência de travadas. Para medir o custo do diagnóstico, faça a mesma volta com as duas variantes e o mesmo perfil.

As diferenças de código da instrumentação em relação à v3.8 local estão em `perf/builds/slim-v3.8-diag.patch`. A comparação por símbolos usa o manifesto da variante e o ELF de `/workspaces/ps4-work/slim-v3.8-diag/package-final/gta4.elf`.

## Referência antes da v3.8

Os resultados dos logs 015 e 016 cobrem as marcas 1.800 a 7.200. Estado do cache, percurso idêntico e cópia exata do TOML não foram confirmados. No log 015, houve 135 quadros acima de 100 ms em 4.864 amostras. No 016, houve 234 nas mesmas 4.864 amostras. Os FPS sustentados foram 17,94 e 18,00.

Registre o resultado de cada hipótese em [experimentos.md](experimentos.md). Para rodar os testes do analisador use `python3 -m unittest discover -s perf`.

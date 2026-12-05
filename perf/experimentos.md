# Experimentos de desempenho no Slim

| Comparação | Hipótese | Evidência | Decisão |
|---|---|---|---|
| v3.6 e v3.7 | A última build pode manter a média e ainda apresentar mais travadas. | Logs 015 e 016 entre as marcas 1.800 e 7.200. FPS de 17,94 e 18,00. Quadros acima de 100 ms passaram de 135 para 234 em 4.864 amostras de cada sessão. Percursos não controlados. | Usar vazão e cauda da distribuição na comparação da v3.8. |
| v3.8 e v3.7 | Recuperar o mixer e reduzir trabalho na captura pode melhorar estabilidade e tempo de quadro. | O manifesto identifica a build preparada. A primeira execução no Slim está pendente. | Comparar o mesmo trajeto e registrar o resultado mesmo se o ganho for zero. |

Para uma nova sessão, anote build, referência do JSON, percurso e duração, perfil usado, estado do cache, hipótese e decisão. Registre qualquer diferença de cenário que limite a comparação.

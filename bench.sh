#!/usr/bin/env bash
# bench.sh — arranca el servidor con la config que quieras probar y ejecuta esto
URL="http://127.0.0.1:8080/v1/completions"

run() {  # $1=etiqueta $2=n_predict $3=archivo_con_prompt
  curl -s "$URL" -H 'Content-Type: application/json' \
    -d "$(python3 -c "
import json,sys
print(json.dumps({'prompt':open(sys.argv[1]).read(),
                  'n_predict':int(sys.argv[2]),
                  'cache_prompt':False,'temperature':0}))" "$3" "$2")" \
  | python3 -c "import json,sys; t=json.load(sys.stdin)['timings']; \
print(f'$1  pp={t[\"prompt_per_second\"]:.1f} t/s  tg={t[\"predicted_per_second\"]:.1f} t/s')"
}

printf 'Explica cómo funciona un transformer.\n' > p_small.txt
python3 -c "print('token '*9000)" > p_big.txt   # ~10k tokens

run "TG corto "  128 p_small.txt
run "TG largo "  128 p_small.txt
run "PP 10k  "   16 p_big.txt

#!/usr/bin/env bash
# LOS AVISOS DE LOS ROBOTS, EN UN SOLO LUGAR (28/12/2026).
#
# GitHub solo le escribe a quien sigue el repo o está nombrado en el texto, y el
# dueño no lo sigue: hasta ese día los robots abrían issues y no le llegaban a
# nadie. Nombrándolo (@dueño) recibe el aviso entero por correo. Por eso el texto
# dice qué pasó, «**Qué hacer:** …» para alguien que no programa, y al final lo
# técnico. En el repo de la app hace lo mismo scripts/avisos.js.
#
#   avisar.sh abrir "<título>" <cuerpo.md>
#       Algo que el dueño tiene que saber: lo nombra. Los robots corren todos los
#       días: si ya hay uno abierto con ese título, le vuelve a escribir solo si la
#       lista («- 2027: …») trae un año o un mes que todavía no le contó.
#
#   avisar.sh falla "<título>" "<qué se pierde>" <error.txt> [semanal]
#       Un robot que terminó con error. Queda anotado SIN nombrarlo: casi siempre
#       la página oficial no contestó y al otro día anda solo. Si falla dos veces
#       seguidas, se lo cuenta el vigía de la app. Con «semanal» lo nombra a la
#       primera: el que corre los lunes no vuelve a probar hasta el otro lunes.
#
#   avisar.sh cerrar "<título>" "<comentario>"
#       Cierra los que estén abiertos con ese título. Lo llama cada robot cuando
#       el problema ya no está: uno viejo abierto calla a los que vienen después
#       (el del tope del SIPA del 08/12/2026 calló otras tres fallas ese mes).
#
# Necesita GH_TOKEN; lo demás lo pone GitHub Actions.
set -euo pipefail

# Los números de los avisos abiertos con ese título exacto, uno por renglón. Se usa
# siempre en un renglón aparte, `x=$(abiertos …)`: adentro de un if o de un for,
# bash no ve el error de GitHub y lo toma por «no hay ninguno».
abiertos() {
  TITULO="$1" gh issue list --state open --search "in:title \"$1\"" --json number,title \
    --jq '.[] | select(.title == env.TITULO) | .number'
}

# De qué habla cada renglón de la lista: «- 2027-01: la tabla dice…» → «- 2027-01».
claves() {
  { grep '^- ' || true; } | cut -d: -f1 | sort -u
}

abrir() {
  local ya contadas
  printf '\nAviso para @%s.\n' "$GITHUB_REPOSITORY_OWNER" >> "$2"
  ya=$(abiertos "$1" | head -n 1)
  if [ -z "$ya" ]; then
    gh issue create --title "$1" --body-file "$2"
    return
  fi
  contadas=$(gh issue view "$ya" --json body,comments --jq '.body, .comments[].body' | claves)
  if [ -n "$(comm -23 <(claves < "$2") <(echo "$contadas"))" ]; then
    gh issue comment "$ya" --body-file "$2"
  else
    echo "Ya hay un aviso abierto que lo cuenta: no se repite."
  fi
}

falla() {
  local titulo=$1 pierde=$2 error=$3 cada=${4:-} cuerpo ya
  cuerpo=$(mktemp)
  {
    echo "El robot terminó con error y no publicó nada: la pizarra quedó como estaba. $pierde"
    echo
    if [ "$cada" = semanal ]; then
      echo "**Qué hacer:** pedile a Claude que lo mire. Este robot corre solo los lunes: si no, recién vuelve a probar en una semana."
    else
      echo "Casi siempre es que la página oficial no contestó. Vuelve a probar mañana, y cuando anda este aviso se cierra solo."
    fi
    echo
    echo "Corrida: $GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID"
    if [ -s "$error" ]; then
      echo
      echo '```'
      tail -n 20 "$error"
      echo '```'
    fi
  } > "$cuerpo"
  if [ "$cada" = semanal ]; then
    abrir "$titulo" "$cuerpo"
    return
  fi
  ya=$(abiertos "$titulo")
  if [ -n "$ya" ]; then
    echo "Ya hay un aviso abierto: no se repite."
  else
    gh issue create --title "$titulo" --body-file "$cuerpo"
  fi
}

cerrar() {
  local cuales n
  cuales=$(abiertos "$1")
  for n in $cuales; do
    gh issue close "$n" --comment "$2"
  done
}

case "${1:-}" in
  abrir | falla | cerrar) "$@" ;;
  *)
    echo "Uso: avisar.sh abrir|falla|cerrar … (mirá la cabecera)" >&2
    exit 2
    ;;
esac

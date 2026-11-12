#!/usr/bin/env bash
# Прогон демо-сценария защиты через curl. Требует запущенный сервер и seed_demo.
set -euo pipefail
API=${API:-http://localhost:8000/api/v1}
PASS='Bootcamp2026!'

login() {
  curl -s -X POST "$API/auth/login/" -H 'Content-Type: application/json' \
    -d "{\"email\":\"$1\",\"password\":\"$PASS\"}" | python3 -c 'import sys,json;print(json.load(sys.stdin)["access"])'
}
call() { # method path token [body]
  curl -s -o /tmp/demo_body -w '%{http_code}' -X "$1" "$API$2" \
    -H "Authorization: Bearer $3" -H 'Content-Type: application/json' \
    ${4:+-d "$4"}
}
step() { echo; echo "── $1"; }

APPLICANT=$(login hadi@campus.ru)
EXECUTOR=$(login bers@campus.ru)
DISPATCHER=$(login tamerlan@campus.ru)
ADMIN=$(login jabrail@campus.ru)
echo "Токены получены."

step "3. Создание заявки (заявитель)"
code=$(call POST /tickets/ "$APPLICANT" '{"title":"Течёт кран на кухне","description":"Лужа под мойкой","priority":"high"}')
echo "HTTP $code"; TICKET=$(python3 -c 'import json;print(json.load(open("/tmp/demo_body"))["id"])')

step "4. Просмотр заявки";        echo "HTTP $(call GET "/tickets/$TICKET/" "$APPLICANT")"
step "11. Заявитель пробует назначить исполнителя (ожидаем 403)"
echo "HTTP $(call POST "/tickets/$TICKET/assign/" "$APPLICANT" "{\"assignee_id\":2}")"; cat /tmp/demo_body; echo

EXEC_ID=$(curl -s "$API/users/?search=bers@campus.ru" -H "Authorization: Bearer $DISPATCHER" | python3 -c 'import sys,json;print(json.load(sys.stdin)["results"][0]["id"])')
step "5. Назначение исполнителя (диспетчер)"; echo "HTTP $(call POST "/tickets/$TICKET/assign/" "$DISPATCHER" "{\"assignee_id\":$EXEC_ID}")"
step "6. Исполнитель берёт в работу";        echo "HTTP $(call POST "/tickets/$TICKET/start/" "$EXECUTOR")"
step "8. Комментарий";                        echo "HTTP $(call POST "/tickets/$TICKET/comments/" "$EXECUTOR" '{"text":"Нужна прокладка, заеду после обеда"}')"
step "8. Завершение";                         echo "HTTP $(call POST "/tickets/$TICKET/complete/" "$EXECUTOR" '{"resolution":"Заменил прокладку"}')"
step "9. Переоткрытие заявителем";            echo "HTTP $(call POST "/tickets/$TICKET/reopen/" "$APPLICANT" '{"reason":"Всё равно капает"}')"
step "12. Второе переоткрытие (ожидаем 409)"
echo "HTTP $(call POST "/tickets/$TICKET/reopen/" "$APPLICANT" '{"reason":"Ещё раз"}')"; cat /tmp/demo_body; echo
step "10. Админ выдаёт роль";                 echo "HTTP $(call POST "/users/$EXEC_ID/roles/" "$ADMIN" '{"role":"dispatcher"}')"
step "10. Админ отзывает роль";               echo "HTTP $(call DELETE "/users/$EXEC_ID/roles/dispatcher/" "$ADMIN")"
step "Запрос без токена (ожидаем 401)";       echo "HTTP $(curl -s -o /dev/null -w '%{http_code}' "$API/tickets/")"

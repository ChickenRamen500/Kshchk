# Веб-переключатель Кшчк: кнопки «ГПТ / Квен» на :9999.
# Управляет контейнерами через смонтированный docker.sock (docker CLI внутри).
# Сборка из корня проекта (context: .., dockerfile: docker/stager/Dockerfile).
FROM python:3.12-alpine
RUN apk add --no-cache docker-cli
COPY docker/stager/server.py /app/server.py
COPY docker/stager/entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh
EXPOSE 9999
ENTRYPOINT ["/app/entrypoint.sh"]

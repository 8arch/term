# 🧪 Добро пожаловать в вашу DevOps-песочницу!

Вы находитесь внутри безопасного Linux-контейнера в папке `/workspace`.
Все файлы, которые вы создадите здесь, сохраняются на вашем компьютере.

## Быстрые мини-задания для практики

### 1. Основы Linux
```bash
pwd                     # Где я сейчас?
ls -la                  # Список файлов и прав
echo "Hello DevOps" > hello.txt
cat hello.txt
```

### 2. Практика Git
```bash
git status              # Посмотреть изменения
git add hello.txt       # Добавить файл в индекс
git commit -m "first"   # Сделать первый коммит
git log --oneline       # Посмотреть историю
```

### 3. Практика Nginx (внутри контейнера)
```bash
nginx -t                # Проверить конфигурацию Nginx
service nginx start     # Запустить учебный Nginx
curl -I http://localhost:80
```

### 4. Практика Docker (изолированная песочница)
```bash
docker ps               # Посмотреть запущенные контейнеры
docker run --rm hello-world
docker run -d --name my-site -p 8081:80 nginx:alpine
curl http://docker-dind:8081
```

# ai-money — 零依赖(stdlib 3.10+),所以镜像就是「装 python + 拷代码」。
# 多架构(amd64/arm64/armv7)由 buildx 交叉构建,GitHub Actions 直接推 ghcr。
# 默认 CMD 跑记账台(serve);docker-compose 里两个服务各自指定 command。
FROM python:3.12-slim

WORKDIR /app

COPY aimoney/ aimoney/

ENV PYTHONUNBUFFERED=1
EXPOSE 17788 17790

# 账本落在 /app/data(容器内),compose 用 ./data:/app/data 把它绑到宿主。
# 以 root 跑:个人主机上最省事的部署方式,宿主 ./data 权限由容器收紧到 600/700。
CMD ["python3", "-m", "aimoney", "serve", "--host", "0.0.0.0", "--port", "17788"]

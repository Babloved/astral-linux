# Бинари

В git не хранятся (крупные). Собираются из исходников или берутся из релиза:

- `mihomo` — ядро, `linux/amd64`:
  ```sh
  cd ../astral/core/src/foss/golang/clash
  CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -tags with_gvisor -trimpath \
    -ldflags "-s -w -X github.com/metacubex/mihomo/constant.Version=v0.1.0-astral" \
    -o <...>/astral-linux/bin/mihomo .
  ```
- `astral-relay` — VK-джойнер, `linux/amd64`:
  ```sh
  cd ../.toolchain/wlb-src/relay
  CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags "-s -w" \
    -o <...>/astral-linux/bin/astral-relay .
  ```

Готовые бинари лежат в релизах GitHub: `astral-linux_<версия>_amd64.deb` и
`astral-linux-<версия>-amd64.tar.gz`.

FROM golang:1.27.5-alpine@sha256:8a75a689dd0c842764e6df05ff6d8a06fd2c2824f3668352f747bef28e6b39fa AS build
WORKDIR /src
COPY go.mod .
COPY app/ app/
ENV CGO_ENABLED=0
RUN go test ./...
ARG REVISION=local
RUN go build -trimpath -ldflags="-s -w -X main.revision=${REVISION}" -o /out/probe ./app

FROM scratch
ARG REVISION=local
LABEL org.opencontainers.image.source="https://github.com/Suffyan-Ali/kubernetes-gitops-cicd" \
      org.opencontainers.image.revision="${REVISION}"
COPY --from=build /out/probe /probe
USER 65532:65532
EXPOSE 8080
ENTRYPOINT ["/probe"]

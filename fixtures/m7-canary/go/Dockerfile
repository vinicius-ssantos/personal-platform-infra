FROM golang:1.27-alpine@sha256:8880bf9b77fb0f31eaf36b526f5a11eeaa808318e3d54468af6ec8771f2229fb AS build
WORKDIR /src
COPY go.mod main.go main_test.go ./
ENV CGO_ENABLED=0 GOTOOLCHAIN=local GOOS=linux GOARCH=amd64
RUN --network=none go test -count=1 -v ./...
ARG REVISION
RUN --network=none test "$REVISION" = A -o "$REVISION" = B -o "$REVISION" = BROKEN
RUN --network=none go build -trimpath -buildvcs=false -ldflags="-s -w -X main.revision=$REVISION" -o /m7 .
FROM scratch
COPY --from=build /m7 /m7
USER 10001:10001
EXPOSE 8080 8443
ENTRYPOINT ["/m7"]

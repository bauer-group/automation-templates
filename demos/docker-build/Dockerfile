FROM alpine:3

# An argument of the build. The provenance shows its value to everybody who can pull the image.
ARG DEMO_VERSION=0.0.0-dev
ENV DEMO_VERSION=$DEMO_VERSION

# No RUN, so that arm64 is built without emulation
CMD ["sh", "-c", "echo \"demo $DEMO_VERSION\""]

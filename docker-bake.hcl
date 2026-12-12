# Declarative build definition for Docling Studio images.
#   docker buildx bake                      # remote variant (default group)
#   docker buildx bake remote local         # both variants
#   TAG=1.2.3 PLATFORMS=linux/amd64,linux/arm64 docker buildx bake --push

variable "TAG" {
  default = "dev"
}

variable "REGISTRY" {
  default = "ghcr.io/scub-france"
}

# Registry ref used for a shared build cache (empty = no cache import/export).
variable "CACHE" {
  default = ""
}

# Comma-separated list of target platforms.
variable "PLATFORMS" {
  default = "linux/amd64"
}

group "default" {
  targets = ["remote"]
}

target "_common" {
  dockerfile = "Dockerfile"
  context    = "."
  args = {
    APP_VERSION = TAG
  }
  platforms  = split(",", PLATFORMS)
  cache-from = CACHE != "" ? ["type=registry,ref=${CACHE}"] : []
  cache-to   = CACHE != "" ? ["type=registry,ref=${CACHE},mode=max,image-manifest=true,oci-mediatypes=true,ignore-error=true"] : []
  provenance = false
}

target "remote" {
  inherits = ["_common"]
  target   = "remote"
  tags     = ["${REGISTRY}/docling-studio:${TAG}"]
}

target "local" {
  inherits = ["_common"]
  target   = "local"
  tags     = ["${REGISTRY}/docling-studio:${TAG}-local"]
  args = {
    BAKE_MODELS    = "true"
    WITH_REASONING = "true"
  }
}

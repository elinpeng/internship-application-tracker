#!/bin/bash
# Runs ONCE, as root, when the EC2 instance first boots (EC2 "user data").
# Installs k3s (a small, certified Kubernetes distribution) and fetches the repo
# so deploy/deploy.sh is available. The AWS CLI and the SSM agent already come
# with Amazon Linux 2023.
set -euxo pipefail

dnf install -y git

# Official k3s installer, pinned to a version so the result is repeatable.
# --disable traefik: we do not use an ingress controller (less memory, less attack surface).
curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION="v1.36.6+k3s1" sh -s - --disable traefik --write-kubeconfig-mode 600

# The repository is public, so no credentials are needed.
git clone https://github.com/elinpeng/internship-application-tracker.git /opt/tracker

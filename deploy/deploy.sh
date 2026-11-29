#!/bin/bash
# Runs ON the EC2 instance, as root. GitHub Actions starts it through AWS SSM:
#   ./deploy/deploy.sh <full ECR image name with tag>
# Uses only the instance's IAM role. There are no stored keys or passwords.
set -euo pipefail

IMAGE="${1:?usage: deploy.sh <image>}"
REGION="${AWS_REGION:-eu-north-1}"
export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
cd "$(dirname "$0")/.."

REGISTRY="${IMAGE%%/*}"

# ECR passwords expire after 12 hours, so a fresh one is stored on every deploy.
# Kubernetes uses it to pull the image. Once pulled, the image stays cached on the node.
kubectl create secret docker-registry ecr-pull \
  --docker-server="$REGISTRY" \
  --docker-username=AWS \
  --docker-password="$(aws ecr get-login-password --region "$REGION")" \
  --dry-run=client -o yaml | kubectl apply -f -
# Pods in the default namespace now use this secret automatically.
kubectl patch serviceaccount default -p '{"imagePullSecrets":[{"name":"ecr-pull"}]}'

# Same manifests as the local setup, plus the NodePort service.
kubectl apply -f k8s/configmap.yaml -f k8s/pvc.yaml -f k8s/service.yaml -f k8s/aws/service-nodeport.yaml

# Swap the local image name for the ECR image, then apply.
sed "s|image: internship-tracker:1.0|image: ${IMAGE}|" k8s/deployment.yaml | kubectl apply -f -

kubectl rollout status deployment/internship-tracker --timeout=180s
curl -fsS http://127.0.0.1:30080/health && echo
echo "Deployed ${IMAGE}"

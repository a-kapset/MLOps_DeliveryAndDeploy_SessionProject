#!/usr/bin/env bash
: <<'DOC'
Запускает Terraform для bootstrap или окружения и пишет лог в reports/terraform/<цель>-<действие>.log.

Использование: infrastructure/scripts/terraform.sh <bootstrap|staging|production> <plan|apply|destroy>
Проект берётся из terraform.tfvars цели. Окружения хранят состояние в бакете <project_id>-tfstate,
который создаёт bootstrap. apply применяет только план, сохранённый предыдущим запуском plan.
В логе идентификатор проекта, его номер и адреса authorized_networks заменяются метками.
DOC
set -euo pipefail

TARGET="${1:?цель: bootstrap, staging или production}"
ACTION="${2:?действие: plan, apply или destroy}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"

case "$TARGET" in
  bootstrap) DIR="$ROOT/infrastructure/bootstrap" ;;
  staging | production) DIR="$ROOT/infrastructure/environments/$TARGET" ;;
  *) echo "неизвестная цель: $TARGET" >&2; exit 2 ;;
esac

if [[ ! -f "$DIR/terraform.tfvars" ]]; then
  echo "нет $DIR/terraform.tfvars: скопируйте terraform.tfvars.example и заполните" >&2
  exit 2
fi
PROJECT_ID="$(sed -n 's/^project_id *= *"\(.*\)"/\1/p' "$DIR/terraform.tfvars")"
MASK=(-e "s/$PROJECT_ID/<project_id>/g" -e "s#projects/[0-9]\{6,\}/#projects/<project_number>/#g")
PROJECT_NUMBER="$(gcloud projects describe "$PROJECT_ID" --format="value(projectNumber)" 2>/dev/null || true)"
if [[ -n "$PROJECT_NUMBER" ]]; then
  MASK+=(-e "s/$PROJECT_NUMBER/<project_number>/g")
fi
for CIDR in $(sed -n 's/.*cidr_block *= *"\(.*\)".*/\1/p' "$DIR/terraform.tfvars"); do
  MASK+=(-e "s#$CIDR#<authorized_network>#g")
done
LOG_DIR="$ROOT/reports/terraform"
LOG="$LOG_DIR/$TARGET-$ACTION.log"
PLAN="$DIR/$TARGET.tfplan"
mkdir -p "$LOG_DIR"
cd "$DIR"

if [[ "$TARGET" == "bootstrap" ]]; then
  terraform init -input=false -no-color
else
  terraform init -input=false -no-color -reconfigure -backend-config="bucket=$PROJECT_ID-tfstate"
fi

{
  echo "# terraform $ACTION, цель $TARGET, $(date -u +%Y-%m-%dT%H:%M:%SZ), $(terraform version | head -1)"
  case "$ACTION" in
    plan) terraform plan -input=false -no-color -out="$PLAN" ;;
    apply) terraform apply -input=false -no-color "$PLAN" ;;
    destroy) terraform destroy -input=false -no-color -auto-approve ;;
    *) echo "неизвестное действие: $ACTION" >&2; exit 2 ;;
  esac
} 2>&1 | sed "${MASK[@]}" | tee "$LOG"
echo "лог: $LOG"

#!/usr/bin/env bash
# Idempotent setup of the WooCommerce demo store (see README.md).
# Run from this folder:  bash setup.sh
set -euo pipefail

SITE_URL="${SITE_URL:-http://localhost:8080}"
ADMIN_USER="${ADMIN_USER:-admin}"
ADMIN_PASSWORD="${ADMIN_PASSWORD:-demo-admin-password}"
ADMIN_EMAIL="${ADMIN_EMAIL:-admin@demo.local}"

# The wordpress:cli image caps PHP at 128 MB; WooCommerce product creation needs more.
wp() {
  docker compose exec -T wpcli php -d memory_limit=1G /usr/local/bin/wp --path=/var/www/html "$@"
}

echo "waiting for the store to answer"
for _ in $(seq 1 60); do
  if curl -sf -o /dev/null "$SITE_URL/wp-login.php"; then break; fi
  sleep 2
done

if wp core is-installed >/dev/null 2>&1; then
  echo "wordpress already installed"
else
  wp core install --url="$SITE_URL" --title="DemoShop" \
    --admin_user="$ADMIN_USER" --admin_password="$ADMIN_PASSWORD" --admin_email="$ADMIN_EMAIL" \
    --skip-email
fi

if wp plugin is-active woocommerce >/dev/null 2>&1; then
  echo "woocommerce already active"
else
  wp plugin install woocommerce --activate
fi

# Pretty permalinks are required for the /wp-json/ routes.
wp rewrite structure '/%postname%/' --hard
wp rewrite flush --hard

# Reviews enabled, ratings on, guests may review.
wp option update woocommerce_enable_reviews yes
wp option update woocommerce_enable_review_rating yes
wp option update woocommerce_review_rating_required no
wp option update comment_registration 0
wp option update default_comment_status open
wp option update woocommerce_allow_marketplace_suggestions no

if [ "$(wp post list --post_type=product --format=count)" -lt 5 ]; then
  echo "creating sample products"
  for index in 1 2 3 4 5; do
    wp wc product create --user="$ADMIN_USER" \
      --name="Demo product $index" \
      --type=simple --status=publish --regular_price="$((index * 10)).00" \
      --description="Sample product $index for the ShopShield demo." 2>/dev/null || true
  done
fi

# Allow WooCommerce REST Basic Auth over plain HTTP and apply Storefront polish for the local demo store.
docker compose exec -T wpcli mkdir -p /var/www/html/wp-content/mu-plugins
docker compose cp mu-plugins/local-basic-auth.php wpcli:/var/www/html/wp-content/mu-plugins/local-basic-auth.php
docker compose cp mu-plugins/storefront-polish.php wpcli:/var/www/html/wp-content/mu-plugins/storefront-polish.php

echo
echo "store ready: $SITE_URL"
echo "admin: $SITE_URL/wp-admin  user=$ADMIN_USER"
echo "create REST keys: WooCommerce -> Settings -> Advanced -> REST API -> Add key (Read/Write)"

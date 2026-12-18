<?php
/**
 * Allow WooCommerce REST Basic Auth over plain HTTP on the local demo store.
 * Never use this in production.
 */
if (
    isset($_SERVER['REQUEST_URI'])
    && strpos($_SERVER['REQUEST_URI'], '/wp-json/wc/') !== false
    && (!empty($_SERVER['PHP_AUTH_USER']) || !empty($_SERVER['HTTP_AUTHORIZATION']))
) {
    $_SERVER['HTTPS'] = 'on';
}

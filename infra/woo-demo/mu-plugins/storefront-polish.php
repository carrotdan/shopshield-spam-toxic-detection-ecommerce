<?php
/**
 * Clean visual polish for the Storefront demo store.
 */
add_action('wp_head', function () {
    ?>
    <style id="shopshield-storefront-polish">
      :root {
        --ss-ink: #0f172a;
        --ss-muted: #64748b;
        --ss-accent: #4f46e5;
        --ss-accent-hover: #4338ca;
        --ss-border: #e2e8f0;
        --ss-bg-soft: #f8fafc;
      }

      body {
        color: var(--ss-ink);
        background-color: #ffffff;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
      }

      .site-header {
        background-color: #ffffff;
        border-bottom: 1px solid var(--ss-border);
        padding-top: 1.25rem;
        margin-bottom: 2rem;
      }

      .site-branding .site-title a {
        font-weight: 800;
        letter-spacing: -0.025em;
        color: var(--ss-ink);
      }

      .site-branding .site-description {
        color: var(--ss-muted);
        font-size: 0.875rem;
      }

      .main-navigation ul.menu > li > a,
      .main-navigation ul.nav-menu > li > a {
        font-weight: 500;
        color: var(--ss-ink);
        padding: 0.9rem 0.85rem;
      }

      .main-navigation ul.menu > li > a:hover,
      .main-navigation ul.menu > li.current-menu-item > a {
        color: var(--ss-accent);
      }

      ul.products li.product {
        background: #ffffff;
        border: 1px solid var(--ss-border);
        border-radius: 12px;
        padding: 1rem;
        transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease;
      }

      ul.products li.product:hover {
        transform: translateY(-3px);
        box-shadow: 0 10px 25px -5px rgba(15, 23, 42, 0.08);
        border-color: #cbd5e1;
      }

      ul.products li.product img {
        width: 100%;
        aspect-ratio: 1 / 1;
        object-fit: cover;
        border-radius: 8px;
        background: var(--ss-bg-soft);
        margin-bottom: 0.75rem;
      }

      ul.products li.product .woocommerce-loop-product__title {
        font-size: 0.98rem;
        font-weight: 600;
        color: var(--ss-ink);
        min-height: 2.5em;
        margin-bottom: 0.35rem;
      }

      ul.products li.product .price {
        font-size: 1rem;
        font-weight: 700;
        color: var(--ss-accent);
        margin-bottom: 0.75rem;
      }

      a.button,
      button.button,
      input.button,
      .added_to_cart {
        border-radius: 8px !important;
        font-weight: 600 !important;
        font-size: 0.875rem !important;
        transition: background-color 0.15s ease;
      }

      button.button.alt,
      a.button.alt,
      .woocommerce #respond input#submit {
        background-color: var(--ss-accent) !important;
        border-color: var(--ss-accent) !important;
        color: #ffffff !important;
      }

      button.button.alt:hover,
      a.button.alt:hover,
      .woocommerce #respond input#submit:hover {
        background-color: var(--ss-accent-hover) !important;
        border-color: var(--ss-accent-hover) !important;
      }

      .widget-area .widget {
        background: var(--ss-bg-soft);
        border: 1px solid var(--ss-border);
        border-radius: 12px;
        padding: 1.15rem;
        margin-bottom: 1.25rem;
      }

      .widget-area .widget .widget-title {
        font-size: 0.95rem;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        color: var(--ss-ink);
        border-bottom: 1px solid var(--ss-border);
        padding-bottom: 0.5rem;
        margin-bottom: 0.85rem;
      }

      .site-footer {
        background-color: var(--ss-bg-soft);
        border-top: 1px solid var(--ss-border);
        color: var(--ss-muted);
      }
    </style>
    <?php
});

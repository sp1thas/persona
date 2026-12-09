// @ts-check
import starlight from '@astrojs/starlight';
import { defineConfig } from 'astro/config';

// Docs pages are generated from ../docs and ../README.md by scripts/sync-docs.mjs.
export default defineConfig({
  site: 'https://sp1thas.github.io',
  base: '/veilkeep',
  integrations: [
    starlight({
      title: 'Veilkeep',
      description:
        'One personal context for all your AI apps, kept as plain markdown in a folder you own, with real names replaced by placeholders.',
      social: [{ icon: 'github', label: 'GitHub', href: 'https://github.com/sp1thas/veilkeep' }],
      sidebar: [
        {
          label: 'Guide',
          items: [
            { label: 'Setup', slug: 'setup' },
            { label: 'Usage', slug: 'usage' },
            { label: 'Upgrading', slug: 'upgrading' },
          ],
        },
        {
          label: 'Reference',
          items: [
            { label: 'How it works', slug: 'how-it-works' },
            { label: 'Data format', slug: 'format' },
            { label: 'Compatibility promise', slug: 'compatibility' },
            { label: 'Security and privacy', slug: 'security' },
            { label: 'Security review brief', slug: 'review/brief' },
            { label: 'Internal pre-review', slug: 'review/internal-pre-review' },
            { label: 'What the vendor sees', slug: 'what-the-vendor-sees' },
            { label: 'Honest limits', slug: 'limits' },
            { label: 'Comparison', slug: 'comparison' },
          ],
        },
        {
          label: 'Integrations',
          items: [{ label: 'Pennyloom (spec)', slug: 'integrations/pennyloom' }],
        },
      ],
    }),
  ],
});

This is a [Next.js](https://nextjs.org) project bootstrapped with [`create-next-app`](https://nextjs.org/docs/app/api-reference/cli/create-next-app).

## Getting Started

First, run the development server:

```bash
npm run dev
# or
yarn dev
# or
pnpm dev
# or
bun dev
```

Open [http://localhost:3000](http://localhost:3000) with your browser to see the result.

You can start editing the page by modifying `app/page.tsx`. The page auto-updates as you edit the file.

This project uses [`next/font`](https://nextjs.org/docs/app/building-your-application/optimizing/fonts) to automatically optimize and load [Geist](https://vercel.com/font), a new font family for Vercel.

## Learn More

To learn more about Next.js, take a look at the following resources:

- [Next.js Documentation](https://nextjs.org/docs) - learn about Next.js features and API.
- [Learn Next.js](https://nextjs.org/learn) - an interactive Next.js tutorial.

You can check out [the Next.js GitHub repository](https://github.com/vercel/next.js) - your feedback and contributions are welcome!

## Design system

Les couleurs, les textes, les arrondis, les icônes et les composants sont visibles dans Storybook :

```bash
npm run storybook
```

Storybook est sur http://localhost:6006. Si des styles manquent à l'écran ou si la page plante, l'arrêter (Ctrl+C) et le relancer.

### Ajouter un composant

Un dossier par composant dans `components/ui/`, avec deux fichiers :

- `NomDuComposant.tsx`
- `NomDuComposant.stories.tsx`

Storybook trouve les histoires tout seul, il n'y a rien à déclarer.

Les noms (composants, variantes, couleurs) sont en anglais, en minuscules pour les variantes, et décrivent l'apparence plutôt que l'usage : `solid-yellow`, pas `primary`.

### Ajouter une icône

- Si elle change de couleur selon son contexte (bouton, survol, fond clair ou foncé) : un composant dans `components/icons/`, avec `currentColor`.
- Si sa couleur ne change jamais (logo, décoration) : un fichier `.svg` dans `public/icons/`.

Elle apparaît dans la page Icons de Storybook sans rien déclarer.

### Ajouter une couleur ou un style de texte

Dans `app/globals.css`, bloc `@theme static`, par exemple :

```css
--color-nom: #123456;
```

La couleur est utilisable tout de suite (`bg-nom`, `text-nom`) et apparaît dans Storybook sans rien écrire d'autre.

## Docker

L'image (`Dockerfile`) lance le serveur autonome de Next.js sur le port 8080, celui qu'attend Clever Cloud.

```bash
docker build -t web web && docker run --rm -p 127.0.0.1:3000:8080 web   # http://localhost:3000
```

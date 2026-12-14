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

## Docker et Clever Cloud

L'image (`Dockerfile`) lance le serveur autonome de Next.js sur le port 8080, celui qu'attend Clever Cloud.

```bash
docker build -t web web && docker run --rm -p 127.0.0.1:3000:8080 web   # http://localhost:3000
```

Clever Cloud construit l'image à partir de ce `Dockerfile` à chaque déploiement. Un merge sur `main` ne déclenche aucun déploiement : comme pour NocoDB (voir `nocodb/README.md`), on lance `clever deploy` depuis `main` à jour, avec [clever-tools](https://www.clever-cloud.com/developers/doc/cli/). L'app est créée une seule fois, depuis la racine du dépôt :

```bash
clever create --type docker --org SMA --region par <nom-de-l-app>
clever env set CC_APP_FOLDER web
clever deploy
```

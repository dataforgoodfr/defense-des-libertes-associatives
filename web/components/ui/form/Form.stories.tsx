import preview from "../../../.storybook/preview";
import { Button } from "../button/Button";
import { Field } from "./Field";
import { Radio } from "./Radio";
import { Select } from "./Select";
import { Textarea } from "./Textarea";

const meta = preview.meta({
  title: "Components/Form",
  decorators: [
    (Story) => (
      <div className="bg-surface-inverse p-10 rounded-card">
        <Story />
      </div>
    ),
  ],
});

export const FieldInput = meta.story({
  name: "Field",
  render: () => (
    <div className="max-w-sm">
      <Field label="Votre nom :" placeholder="Ex : Paul Dupont" />
    </div>
  ),
});

export const TextareaInput = meta.story({
  name: "Textarea",
  render: () => (
    <div className="max-w-xl">
      <Textarea
        label="Pouvez-vous nous décrire l’atteinte en quelques lignes ?"
        placeholder="Décrivez le contexte"
      />
    </div>
  ),
});

export const SelectInput = meta.story({
  name: "Select",
  render: () => (
    <div className="max-w-sm">
      <Select
        label="Précisez le secteur culturel concerné :"
        placeholder="Sélectionner un secteur"
      >
        <option>Musique</option>
        <option>Cinéma</option>
      </Select>
    </div>
  ),
});

export const RadioInput = meta.story({
  name: "Radio",
  render: () => (
    <fieldset className="flex flex-col gap-1">
      <legend className="text-p2 text-foreground-inverse">
        Etes-vous directement concerné.e ?
      </legend>
      <div className="flex gap-16 pt-4">
        <Radio name="concerned" value="yes" label="Oui" />
        <Radio name="concerned" value="no" label="Non" />
      </div>
    </fieldset>
  ),
});

export const SubmitButton = meta.story({
  name: "Submit",
  render: () => <Button type="submit">Envoyer le formulaire</Button>,
});

export const FullForm = meta.story({
  name: "Full form",
  render: () => (
    <form className="grid max-w-4xl grid-cols-2 gap-x-10 gap-y-10">
      <Field label="Votre nom :" placeholder="Ex : Paul Dupont" />
      <Field
        label="Votre mail ou téléphone, pour vous contacter :"
        placeholder="Ex : adresse@mail.com"
      />
      <Field
        label="Code postal de la ville où a eu lieu l’atteinte :"
        placeholder="Ex : 44000 Nantes"
      />
      <fieldset className="flex flex-col gap-1">
        <legend className="text-p2 text-foreground-inverse">
          Etes-vous directement concerné.e ?
        </legend>
        <div className="flex gap-16 pt-4">
          <Radio name="concerned-full" value="yes" label="Oui" />
          <Radio name="concerned-full" value="no" label="Non" />
        </div>
      </fieldset>
      <Select
        label="Précisez le secteur culturel concerné :"
        placeholder="Sélectionner un secteur"
      >
        <option>Musique</option>
        <option>Cinéma</option>
      </Select>
      <Select
        label="Précisez le type d’atteinte :"
        placeholder="Sélectionner un type d’atteinte"
      >
        <option>Censure</option>
        <option>Pression financière</option>
      </Select>
      <Select
        label="Précisez l’auteur de l’atteinte :"
        placeholder="Sélectionner un auteur"
      >
        <option>Collectivité</option>
        <option>État</option>
      </Select>
      <Select
        label="Précisez la raison invoquée par l’auteur :"
        placeholder="Sélectionner une raison"
      >
        <option>Contenu</option>
        <option>Sécurité</option>
      </Select>
      <div className="col-span-2">
        <Textarea
          label="Pouvez-vous nous décrire l’atteinte en quelques lignes ?"
          placeholder="Décrivez le contexte"
        />
      </div>
      <div className="col-span-2">
        <Textarea
          label="Cette affaire a-t-elle déjà été évoquée dans des medias ? Pouvez-vous les citer et transmettre les liens ?"
          placeholder="Indiquez les potentiels liens médiatiques"
        />
      </div>
      <div className="col-span-2 flex items-center justify-center gap-10">
        <button
          type="reset"
          className="cursor-pointer text-p1 text-foreground-inverse underline"
        >
          Réinitialiser
        </button>
        <Button type="submit">Envoyer le formulaire</Button>
      </div>
    </form>
  ),
});

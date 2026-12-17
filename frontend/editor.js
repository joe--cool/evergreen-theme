import { defaultKeymap } from "@codemirror/commands";
import { HighlightStyle, StreamLanguage, syntaxHighlighting } from "@codemirror/language";
import { EditorState } from "@codemirror/state";
import { EditorView, highlightActiveLine, keymap, lineNumbers } from "@codemirror/view";
import { tags } from "@lezer/highlight";

const grammars = {
  css: async () => (await import("@codemirror/lang-css")).css(),
  json: async () => (await import("@codemirror/lang-json")).json(),
  lua: async () => StreamLanguage.define((await import("@codemirror/legacy-modes/mode/lua")).lua),
  python: async () => (await import("@codemirror/lang-python")).python(),
  toml: async () => StreamLanguage.define((await import("@codemirror/legacy-modes/mode/toml")).toml),
  xml: async () => (await import("@codemirror/lang-xml")).xml(),
};

const syntax = HighlightStyle.define([
  {tag: tags.comment, color: "var(--file-comment)"},
  {tag: [tags.keyword, tags.operatorKeyword, tags.controlKeyword], color: "var(--file-keyword)", fontWeight: "600"},
  {tag: [tags.string, tags.regexp, tags.attributeValue], color: "var(--file-string)"},
  {tag: [tags.number, tags.bool, tags.null, tags.atom], color: "var(--file-number)"},
  {tag: [tags.typeName, tags.propertyName, tags.tagName, tags.attributeName], color: "var(--file-type)"},
]);

const theme = EditorView.theme({
  "&": {backgroundColor: "var(--file-background)", color: "var(--file-ink)"},
  "&.cm-focused": {outline: "2px solid var(--file-focus)", outlineOffset: "-2px"},
  ".cm-gutters": {
    backgroundColor: "var(--file-surface)",
    color: "var(--file-gutter)",
    borderRight: "1px solid var(--file-focus)",
  },
  ".cm-activeLine": {boxShadow: "inset 2px 0 var(--file-focus)"},
  ".cm-content": {caretColor: "var(--file-ink)"},
  ".cm-content ::selection": {
    backgroundColor: "var(--file-selection)",
    color: "var(--file-selection-ink)",
  },
});

export async function mountReadOnlyEditor(parent, source, language, filename, canMount) {
  const grammar = grammars[language] ? await grammars[language]() : [];
  if (!canMount()) return null;
  return new EditorView({
    parent,
    state: EditorState.create({
      doc: source,
      extensions: [
        EditorState.readOnly.of(true),
        EditorView.editable.of(false),
        EditorView.contentAttributes.of({tabindex: "0", "aria-label": filename, "aria-readonly": "true"}),
        lineNumbers(),
        highlightActiveLine(),
        keymap.of(defaultKeymap),
        grammar,
        syntaxHighlighting(syntax),
        theme,
      ],
    }),
  });
}

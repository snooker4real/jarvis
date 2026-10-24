---
name: vault-cleanup
description: Range le vault — résume les notes de raw/ dans des articles wiki/ liés.
---

1. Lis les notes de `raw/` qui ne sont pas encore marquées `tags: [traité]`.
2. Pour chacune, ajoute ou complète l'article correspondant dans `wiki/` (un sujet par note, liens `[[...]]`).
3. Ajoute `traité` aux tags de la note `raw/` d'origine. Ne supprime rien.
4. Écris le bilan dans `outputs/AAAA-MM-JJ-vault-cleanup.md` : notes traitées, articles créés ou modifiés.
5. Termine par un résumé de deux phrases maximum.

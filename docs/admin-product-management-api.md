# Contrato de gerenciamento de produtos

Esta entrega reutiliza as tabelas `product`, `description`, `category`,
`category_product_link`, `stock`, `stock_movement` e `product_image`. Nenhuma
migração de banco é necessária.

Todas as rotas administrativas exigem um token de usuário com papel `admin`.
Credenciais privilegiadas do Supabase Storage permanecem exclusivamente no
backend.

## Fluxo de cadastro e publicação

`POST /api/v1/products` aceita os campos existentes do produto e também:

- `description`: `{ text, usage_tips?, ingredients? }`;
- `category_ids`: IDs de categorias existentes;
- `stock_quantity`: inteiro maior ou igual a zero.

O produto é sempre criado como rascunho (`active=false`), mesmo quando um
cliente antigo envia `active=true`. Depois do upload das imagens, use
`POST /api/v1/products/{id}/publish`. A API só publica produtos com descrição,
categoria, imagem, preço positivo e estoque positivo. Use `/unpublish` para
retirá-los da vitrine sem apagar histórico ou vínculos com pedidos.

## Consulta e edição

- `GET /products/admin/categories`: opções de categoria.
- `GET /products/admin/all`: lista completa; aceita `search`, `status`
  (`draft` ou `published`) e `category_id`.
- `GET /products/admin/{id}`: dados administrativos completos.
- `PATCH /products/{id}`: altera os campos básicos, descrição, categorias e
  quantidade absoluta em estoque. Ajustes de estoque geram movimento do tipo
  `ADJUSTMENT`. Envie `expected_stock_quantity` com o saldo exibido ao abrir a
  edição: se uma venda, reserva ou entrada alterou o saldo nesse intervalo, a
  API responde `409` com `detail.current_quantity` e não grava nada. Um saldo
  igual ao atual não cria movimento vazio.

## Estoque

- `POST /products/{id}/stock/adjustments`: `{ quantity, expected_quantity?, reason? }`.
  Define o saldo absoluto, registra `ADJUSTMENT` com o motivo informado e
  devolve `previous_quantity`, `quantity`, `difference` e `changed`. Usa a
  mesma proteção `409` de `PATCH`. Produtos antigos sem linha de saldo
  recebem uma no primeiro ajuste.
- `GET /products/{id}/stock/movements?limit=20`: últimas movimentações
  (entrada, saída, ajuste, devolução), da mais recente para a mais antiga.

### Por que o estoque "não refletia"

O formulário de edição sempre enviava a quantidade exibida ao abri-lo. Se um
checkout reservasse unidades enquanto o formulário estava aberto, salvar
qualquer outro campo regravava o saldo antigo e apagava a reserva. A
verificação de saldo esperado elimina essa sobrescrita silenciosa.

## Imagens

`POST /products/{id}/images/upload` recebe JPG, PNG ou WEBP. A ordem deve ser
um inteiro positivo; imagens existentes são deslocadas quando uma posição
ocupada é usada. `POST /products/{id}/images/{image_id}/primary` move a imagem
selecionada para a primeira posição. A imagem de ordem 1 é a principal do
catálogo público.

O endpoint legado de exclusão continua disponível por compatibilidade e
recusa produtos com vínculos protegidos. O painel administrativo não o usa:
arquivamento nesta etapa significa retirar o produto da vitrine.

## Edição completa, marcas, arquivamento e duplicação

> **Migração obrigatória antes do deploy:**
> `supabase/migrations/20261203090000_product_archive.sql` adiciona
> `product.archived_at`. O backend passa a ler essa coluna em todas as consultas
> de produto; publique a migração antes da nova versão da API.

- `PATCH /products/{id}` também aceita `brand_id`, `volume`, `product_type`,
  `target_audience`, `skin_type`, `hair_type`, `color`, `fragrance`, `spf`,
  `vegan`, `cruelty_free`, `hypoallergenic` e as medidas de envio. Enviar
  `null` (ou texto em branco) limpa um atributo opcional; `null` em `name`,
  `price`, `slug` e nos booleanos mantém o valor atual.
- Respostas administrativas incluem `brand`, `status` (`draft`, `published` ou
  `archived`), `archived_at`, datas e todos os atributos acima.
- `GET /products/admin/all` aceita `status=archived` e `brand_id`. Sem
  `status=archived`, produtos arquivados não aparecem na lista.
- `POST /products/{id}/archive`: retira da vitrine e arquiva. Pedidos,
  movimentações e imagens continuam vinculados. `POST /products/{id}/unarchive`
  restaura como rascunho. Publicar um produto arquivado retorna `409`.
- `POST /products/{id}/duplicate`: cria um rascunho "(cópia)" com atributos,
  descrição, categorias ativas, marca e imagens (as mesmas URLs). Estoque começa
  em zero; fornecedores e histórico não são copiados.
- `DELETE /products/{id}/images/{image_id}`: remove o vínculo da imagem e
  reordena as demais. Um produto publicado não pode ficar sem imagem (`409`).
  O arquivo no Storage não é apagado, porque cópias podem referenciá-lo.

### Marcas

- `GET /brands` (público) e `GET /brands/admin` (com `product_count`).
- `POST /brands/admin`, `PATCH /brands/admin/{id}`: nome único sem diferenciar
  maiúsculas; espaços repetidos são normalizados.
- `DELETE /brands/admin/{id}`: `409` enquanto houver produtos da marca.

O catálogo público (`GET /products`) passa a incluir `brand` (nome ou `null`).

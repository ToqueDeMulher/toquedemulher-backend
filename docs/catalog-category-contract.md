# Contrato de categorias do catálogo

`GET /api/v1/categories` é público e retorna somente categorias ativas. As rotas sob
`/api/v1/categories/admin` exigem administrador e permitem listar, criar, editar,
desativar e excluir categorias sem vínculos.

Cada categoria possui nome e slug únicos, descrição, categoria pai opcional, imagem,
ordem e estado ativo. Produtos mantêm a relação muitos-para-muitos existente e passam
a registrar `primary_category_id`; o identificador do produto e seus vínculos de
imagem, estoque, avaliações e pedidos não são recriados durante uma reclassificação.

A exclusão retorna `409` quando a categoria contém produtos ou subcategorias. Nesse
caso, o painel deve reclassificar os itens ou desativar a categoria. Categorias inativas
não aceitam novos vínculos e não são expostas no catálogo público.

## Migração

Execute `supabase/migrations/20261202120000_expand_catalog_categories.sql` no fluxo
normal de migrações do ambiente. Ela preserva linhas existentes, gera slugs e escolhe
como principal o menor vínculo de categoria já existente. A migração falha de forma
segura se os dados existentes produzirem nomes ou slugs duplicados; faça uma revisão
dos dados antes de reaplicá-la. Ela não cria a taxonomia sugerida nem altera dados de
produção automaticamente.

O backend acessa essas tabelas com a credencial de servidor. RLS permanece habilitado;
nenhuma chave privilegiada ou operação administrativa é exposta ao frontend.

# CMS do carrossel da página inicial

O carrossel segue o mesmo modelo da faixa de avisos: existe um único rascunho
privado, uma revisão publicada e o histórico arquivado. Salvar nunca publica.

## Migração e configuração

1. Aplique `supabase/migrations/20261203100000_banner_content_revisions.sql`
   antes de publicar esta versão da API. Ela cria `banner_revision`,
   `banner_slide` e `banner_asset`, todas com RLS habilitado e sem políticas
   para os papéis do Data API.
2. As imagens vão para o bucket público já usado pelos produtos
   (`SUPABASE_BUCKET`, padrão `product-images`), na pasta
   `SUPABASE_BANNER_FOLDER` (padrão `banners`). Não há variável nova
   obrigatória. `BANNER_IMAGE_MAX_BYTES` (padrão 8 MB) limita o envio.
3. A `SUPABASE_SERVICE_ROLE_KEY` continua apenas no backend.

## Rotas públicas

`GET /api/v1/banners` devolve `{ source, slides }`. Antes da primeira
publicação, `source` é `fallback` e `slides` é vazio: a loja continua exibindo
os banners embutidos no frontend. Depois, retorna apenas os banners ativos da
revisão publicada.

## Rotas administrativas (papel `admin`)

| Rota | Efeito |
| --- | --- |
| `GET /banners/admin/draft` | Rascunho atual (criado a partir do publicado), a revisão publicada e `has_unpublished_changes`. |
| `PUT /banners/admin/draft` | Substitui os banners do rascunho. Até 8 banners, posições sequenciais. |
| `POST /banners/admin/publish` | Publica o rascunho; exige ao menos um banner ativo. |
| `POST /banners/admin/discard` | Descarta o rascunho e recria a partir do publicado. |
| `POST /banners/admin/assets` | Upload multipart (`file`, `variant=desktop|mobile`). |
| `GET /banners/admin/assets` | Biblioteca de imagens com `in_use`. |
| `DELETE /banners/admin/assets/{id}` | Remove arquivo e registro, se não estiver em uso. |
| `POST /banners/admin/assets/cleanup` | Remove envios nunca usados com mais de 60 minutos. |

Cada banner tem `banner_key`, identidade estável entre revisões, para o painel
indicar o que já está publicado, o que mudou e o que é novo.

## Validações e segurança

- O tipo do arquivo é identificado pelos bytes (PNG, JPEG ou WebP), não pela
  extensão nem pelo `Content-Type` enviado. SVG e outros formatos são
  recusados. Largura mínima: 1200 px (computador) e 600 px (celular); máximo
  de 8000 px por lado.
- Os nomes no Storage são aleatórios e imutáveis, com cache de um ano.
- Banners só aceitam imagens registradas em `banner_asset`, isto é, enviadas
  pelo painel. A imagem de computador precisa ser da variante `desktop`.
- Destinos aceitam apenas caminhos internos (`/categoria/...`), como na faixa
  de avisos.
- Nenhum arquivo referenciado pelo rascunho, pela revisão publicada ou pelo
  histórico é apagado (verificação na API e chave estrangeira
  `ON DELETE RESTRICT` no banco).

## Otimização

O painel redimensiona e converte as imagens para WebP no navegador antes do
envio (até 2400 px para computador e 1200 px para celular). A API valida o
resultado e não decodifica imagens.

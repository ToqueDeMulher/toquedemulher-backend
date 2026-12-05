from uuid import UUID
from fastapi import HTTPException
from sqlmodel import select
from app.models.product import Product
from app.models.stock import Stock
from app.api.dependencies import _SessionDep
from app.models.stockMovement import StockMovementType
from app.services.stockMovementService import create_stock_movement
from app.core.time import utc_now

class StockService():

    @staticmethod
    def get_product_by_slug(slug: str, session: _SessionDep) -> Product:
        # Serialize administrative writes without blocking FK checks from checkout.
        product = session.exec(select(Product).where(Product.slug == slug)
                               .with_for_update(key_share=True)).first()

        if not product:
            raise HTTPException(status_code=404,detail="Produto não encontrado")

        return product

    @staticmethod
    def get_stock_by_product_id(product_id: UUID, session: _SessionDep) -> Stock:
        stock = session.exec(select(Stock).where(Stock.product_id == product_id)
                             .with_for_update().execution_options(populate_existing=True)).first()

        if not stock:
            raise HTTPException(status_code=404,detail="Produto fora de estoque")

        return stock

    @staticmethod
    def decrease_locked_stock_quantity(
        product: Product,
        stock: Stock,
        quantity_to_remove: int,
        session: _SessionDep,
        order_id: UUID | None = None,
        reason: str = "Saída de estoque",
    ) -> Stock:
        if quantity_to_remove <= 0:
            raise HTTPException(status_code=400,detail="A quantidade removida deve ser maior que zero")

        if stock.total_quantity < quantity_to_remove:
            raise HTTPException(status_code=400,detail=f"Estoque insuficiente para o produto {product.name}")

        stock.total_quantity -= quantity_to_remove
        stock.updated_at = utc_now()

        create_stock_movement(
            session=session,
            product_id=product.id,
            stock_id=stock.id,
            movement_type=StockMovementType.OUT,
            quantity=quantity_to_remove,
            reason=reason,
            order_id=order_id,
        )

        session.add(stock)

        return stock

    @staticmethod
    def decrease_stock_quantity(
        slug: str,
        quantity_to_remove: int,
        session: _SessionDep,
        order_id: UUID | None = None,
        reason: str = "Saída de estoque",
    ) -> Stock:
        product = StockService.get_product_by_slug(slug=slug, session=session)
        stock = StockService.get_stock_by_product_id(product_id=product.id, session=session)

        return StockService.decrease_locked_stock_quantity(
            product=product,
            stock=stock,
            quantity_to_remove=quantity_to_remove,
            session=session,
            order_id=order_id,
            reason=reason,
        )

    @staticmethod
    def adjust_stock_quantity(slug: str, quantity: int, session: _SessionDep):
        product = StockService.get_product_by_slug(slug=slug, session=session)
        stock, old_quantity, difference = StockService.set_locked_quantity(
            product=product, quantity=quantity, session=session,
        )
        return product, stock, old_quantity, difference

    @staticmethod
    def adjust_product_stock(
        product_id: UUID,
        quantity: int,
        session: _SessionDep,
        expected_quantity: int | None = None,
        reason: str | None = None,
    ):
        """Set an absolute balance only if it still matches what the administrator saw.

        Checkout reservations and supplier entries change the same row. Without the
        expected balance, a form opened before a sale would silently overwrite it.
        """
        product = session.exec(select(Product).where(Product.id == product_id)
                               .with_for_update(key_share=True)).first()
        if not product:
            raise HTTPException(status_code=404, detail="Produto não encontrado")
        return product, *StockService.set_locked_quantity(
            product=product, quantity=quantity, session=session,
            expected_quantity=expected_quantity, reason=reason,
        )

    @staticmethod
    def set_locked_quantity(
        product: Product,
        quantity: int,
        session: _SessionDep,
        expected_quantity: int | None = None,
        reason: str | None = None,
    ):
        if quantity < 0:
            raise HTTPException(status_code=400,detail="A quantidade não pode ser negativa")

        stock = session.exec(select(Stock).where(Stock.product_id == product.id)
                             .with_for_update().execution_options(populate_existing=True)).first()
        if stock is None:
            # Older products may predate the balance row; the first adjustment creates it.
            stock = Stock(product_id=product.id, total_quantity=0)
            session.add(stock)
            session.flush()
        old_quantity = stock.total_quantity

        if expected_quantity is not None and expected_quantity != old_quantity:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": (
                        "O estoque mudou por outra operação desde que a tela foi aberta. "
                        f"Saldo atual: {old_quantity}. Confira e tente novamente."
                    ),
                    "current_quantity": old_quantity,
                },
            )

        difference = quantity - old_quantity
        if difference == 0:
            return stock, old_quantity, 0

        stock.total_quantity = quantity
        stock.updated_at = utc_now()

        note = f"Antes: {old_quantity}, depois: {quantity}"
        create_stock_movement(
            session=session,
            product_id=product.id,
            stock_id=stock.id,
            movement_type=StockMovementType.ADJUSTMENT,
            quantity=difference,
            reason=f"{reason.strip()} ({note})" if reason and reason.strip()
            else f"Ajuste manual de estoque. {note}",
        )

        session.add(stock)

        return stock, old_quantity, difference

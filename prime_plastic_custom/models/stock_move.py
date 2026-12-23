from odoo import fields, models,api


class StockMove(models.Model):
    _inherit = 'stock.move'

    product_standard_weight = fields.Float(
        string="P.S.W (kg)",
        compute='_compute_product_standard_weight',
        store=True,
        precompute=True,
        digits='Stock Weight',
    )

    @api.depends('product_id')
    def _compute_product_standard_weight(self):
        for line in self:
            line.product_standard_weight = line.product_id.product_standard_weight


    receiving_weight = fields.Float(
        string="Rec.Weight (kg)",
        digits='Stock Weight',
    )
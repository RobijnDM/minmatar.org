import { experimental_AstroContainer as AstroContainer } from 'astro/container'
import { expect, test } from 'vitest'
import LoyaltyOrderActions from '@components/blocks/LoyaltyOrderActions.astro'

const order = {
    id: 12, side: 'sell', quantity: 800000, quantity_claimed: 800000, quantity_remaining: 0, isk_per_lp: 700,
    status: 'claimed', created_by_user_id: 1, created_by_name: 'Seller', destination_character_name: '',
    claims: [{ id: 3, claimed_by_user_id: 2 }],
}

async function menu(props: Record<string, unknown>) {
    const container = await AstroContainer.create()
    return (await container.renderToString(LoyaltyOrderActions, { props: { order, is_logged_in: true, ...props } as any }))
        .replace(/&#34;|&quot;/g, '"').replace(/&#38;|&amp;/g, '&').replace(/&gt;/g, '>')
}

test('cancelling and releasing ask in the pop-up first, naming the order', async () => {
    const html = await menu({ current_user_id: 9, can_manage_buyback: true })
    expect(html).not.toContain('action-menu-item__confirm')
    expect(html.match(/show_destructive_confirm\(/g)).toHaveLength(2)
    expect(html.match(/"target":"#12 · 800,000 LP · Seller"/g)).toHaveLength(2)
    expect(html).toContain("accepted && set_status(12, 'cancelled')")
    expect(html).toContain('accepted && release_claim(12)')
    expect(html).toContain('Every claim on it is removed, and the order reopens.')
})

test('a converter releases only their own claim, and is told so', async () => {
    const html = await menu({ current_user_id: 2 })
    expect(html).toContain('Your claim is removed, and the order reopens.')
    expect(html).not.toContain('Every claim')
    expect(html).not.toContain("'cancelled'")
})

test('a seller without a name still gets the order and its LP', async () => {
    const html = await menu({ current_user_id: 9, can_manage_buyback: true, order: { ...order, created_by_name: null } })
    expect(html).toContain('"target":"#12 · 800,000 LP"')
})

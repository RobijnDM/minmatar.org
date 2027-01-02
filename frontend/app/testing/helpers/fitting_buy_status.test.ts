import { describe, expect, it } from 'vitest'
import {
    fitting_buy_status_color,
    fitting_buy_order_name,
    fitting_buy_status_label,
    is_fitting_buy_complete,
    normalize_fitting_buy_status,
} from '@helpers/fitting_buy_status'

const t = (key: string) => key

describe('fitting buy status', () => {
    it('renames purchased to completed', () => {
        expect(normalize_fitting_buy_status('purchased')).toBe('completed')
        expect(is_fitting_buy_complete('purchased')).toBe(true)
        expect(is_fitting_buy_complete('completed')).toBe(true)
        expect(is_fitting_buy_complete('draft')).toBe(false)
        expect(fitting_buy_status_label('purchased', t)).toBe(
            'fitting_buy.status.completed',
        )
        expect(fitting_buy_status_color('completed')).toBe('green')
    })
})

it('fitting_buy_order_name names three fits, counts the rest, and falls back to the number', () => {
    const words: Record<string, string> = {
        'fitting_buy.order_id': 'Order #{id}',
        'fitting_buy.landed_more': '{names}, and {count} more',
    }
    const t = (key: string) => words[key]
    const line = (quantity: number, fitting_name: string) => ({ quantity, fitting_name })
    const fits = [line(4, 'Torpedo Typhoon'), line(2, 'Cap $& Guardian'), line(1, 'Scimitar'), line(9, 'Rifter')]

    expect(fitting_buy_order_name({ id: 7, lines: fits.slice(0, 1) }, t)).toBe('4 Torpedo Typhoon')
    expect(fitting_buy_order_name({ id: 7, lines: fits.slice(0, 3) }, t)).toBe('4 Torpedo Typhoon, 2 Cap $& Guardian, 1 Scimitar')
    expect(fitting_buy_order_name({ id: 7, lines: fits }, t)).toBe('4 Torpedo Typhoon, 2 Cap $& Guardian, 1 Scimitar, and 1 more')
    expect(fitting_buy_order_name({ id: 7, lines: [] }, t)).toBe('Order #7')
})

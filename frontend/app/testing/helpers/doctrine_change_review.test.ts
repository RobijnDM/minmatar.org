import { describe, expect, test } from 'vitest'
import { proposed_eft } from '@helpers/doctrine_change_review'

const diff = (field: string, ...lines: [string, string][]) => ({ field, label: field, lines: lines.map(([kind, text]) => ({ kind, text })) })

describe('proposed_eft', () => {
    test('keeps unchanged and added lines in order, with the blank lines between racks', () => {
        expect(proposed_eft(diff('eft_format',
            ['same', '[Nidhoggur, [FL33T] Nidhoggur]'], ['same', ''], ['add', 'Armor Plate'], ['same', 'Damage Control II'],
            ['del', 'Old Membrane'], ['same', ''], ['add', 'Drone Navigation Computer II'],
        ))).toBe('[Nidhoggur, [FL33T] Nidhoggur]\n\nArmor Plate\nDamage Control II\n\nDrone Navigation Computer II')
    })

    test('a proposed refit is a fit too, a removed one is not', () => {
        expect(proposed_eft(diff('refit', ['same', '[Rifter, Shield]'], ['add', 'Gyrostabilizer II']))).toBe('[Rifter, Shield]\nGyrostabilizer II')
        expect(proposed_eft(diff('refit', ['del', '[Rifter, Shield]'], ['del', 'Gyrostabilizer II']))).toBeNull()
    })

    test('a changed name or description is no fit', () => {
        expect(proposed_eft(diff('description', ['add', 'Bring one web.']))).toBeNull()
    })
})

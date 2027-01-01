#    Copyright (C) 2023 David Mossakowski
#
#    This program is free software: you can redistribute it and/or modify
#    it under the terms of the GNU General Public License as published by
#    the Free Software Foundation, either version 3 of the License, or
#    (at your option) any later version.

#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU General Public License for more details.

#    You should have received a copy of the GNU General Public License
#    along with this program.  If not, see <https://www.gnu.org/licenses/>.


import base64
import json
import os
import re
import glob
import random
from datetime import datetime, date, timedelta
import time
from collections import Counter
import tracemalloc
import sqlite3 as lite
import uuid
import copy
from threading import RLock
import csv
import unicodedata

import requests

from CalculationStrategy import CalculationStrategy
from CalculationStrategyFsgt import CalculationStrategyFsgt0, CalculationStrategyFsgt1, CalculationStrategyFsgt2
import skala_db
import activities_db

from src.User import User
from src.Gym import Gym

sql_lock = RLock()
from flask import Flask, redirect, url_for, session, request, render_template, send_file, jsonify, Response, \
    stream_with_context, copy_current_request_context, g, has_request_context

from functools import lru_cache
import logging

DATA_DIRECTORY = os.getenv('DATA_DIRECTORY')

if DATA_DIRECTORY is None:
    DATA_DIRECTORY = os.getcwd()

#PLAYLISTS_DB = DATA_DIRECTORY + "/db/playlists.sqlite"
COMPETITIONS_DB = DATA_DIRECTORY + "/db/competitions.sqlite"

# ID, date, name, location
COMPETITIONS_TABLE = "competitions"
# ID, name, club, m/f, list of climbs
USERS_TABLE = "climbers"
ROUTES_TABLE = "routes"
ROUTES_CLIMBED_TABLE = "routes_climbed"
GYM_TABLE = "gyms"
#comps = {}
#climbers = {}


colors = { 'Vert':'#2E8B57',
'Vert marbré':'#2E8B57',
'Rouge':'#FF0000',
'Rouge marbré':'#FF0000',
'Gris':'#708090',
'Marron':'#A0522D',
'Rose marbré':'#FF69B4',
'Jaune':'#FFFF00',
'Orange':'#FFA500',
'Rose':'#FF69B4',
'Mauve':'#800080',
'Blanc':'#FFFFFF',
'Bleu':'#0000FF',
'Bleu marbré':'#0000FF',
'Noir':'#000000',
'Noir marbré':'#000000',
'Violet': '#9400D3',
'Saumon':'#FFE4C4'}

# Mapping of club names to gym IDs
CLUB_TO_GYMID = {
    'ROC 14': '005d3b0d78b5477db673f6424b0fbeba',
    'Entente Sportive de Nanterre': '1',
    'ESC XV': '591a28aa8e924d25a3c9c0cc6a0c883f',
    'US Ivry': '8b797c6675934ad197b15d6f7950c8e2',
    'RSC Champigny': 'ca09c1dab6c04bb7b8e224bd9344d4c9',
    'US Fontenay': '1a088f939d1b4a82a359bda05fed0f24',
    'USF Escalade': '1a088f939d1b4a82a359bda05fed0f24',
    'CPS 10 - Faites le mur': '20605d959edc4bee8a212935973590e4',
    'AS Pierrefitte': 'a247c13c9ae54e898d2651cf7369145a',
    'Grimpe Heureuse de Pierrefitte': 'a247c13c9ae54e898d2651cf7369145a',
    'US Ivry - Orme au Chat' : '8b797c6675934ad197b15d6f7950c8e2'
}


#categories = {0:"Séniors 16-49 ans | Ado 12-13", 
#              1:"Titane 50-64 ans | Ado 14-15 ", 
#              2: "Diamant 65 ans et + | Ado 16-17"}

#categories_ado = {0:"Ado 12-13", 
#              1:"Ado 14-15 ", 
#              2: "Ado 16-17"}


#last 44 
clubs = {               
    40:"11C+",
    0:"APACHE" , 111:"Argenteuil Grimpe", 2:"AS Noiseraie Champy" , 
                       4:"ASG Bagnolet"  , 5:"Athletic Club Bobigny", 6:"Au Pied du Mur (APDM)" ,
                       7:"Chelles Grimpe"  , 8:"Cimes 19"  , 9:"CMA Plein Air", 
                       44: "Cordée 13",
                       10:"Faites le Mur - CPS10" , 
                       42:"CSMG Escalade - Gennevilliers",
                       11:"Dahu 91" , 
                       43: "EMA - Maisons-Alfort",
                       41:"EscaladA'sceaux",
                       39:"Escalade Populaire Montreuilloise",
                       12:"Entente Sportive Aérospatial Mureaux(ESAM)" ,
                       14:"ESC 11", 15:"ESC15"   ,16:"Espérance Sportive Stains",
                      17:"Grimpe 13"   ,
                      38:"Grimpe Fertoise Pays de Brie",
                      3:"Grimpe heureuse de Pierrefitte" ,
                      18:"Grimpe Tremblay Dégaine", 19:"GrimpO6"   ,
                      20:"Groupe Escalade Saint Thibault"  ,
                      21:"Le Mur 20"  ,
                      1:"Nanterre Grimpe"  ,
                      22:"Neuf-a-pic", 23:"Quatre +"  ,24:"ROC14"  , 25:"RSCC ESCALADE MONTAGNE RANDONNEE",
                      26:"RSC Montreuillois"   ,27:"SNECMA Sports Corbeil", 28:"SNECMA Sports Genevilliers"   ,
                      29:"Union Sportive Saint Arnoult", 30:"US Fontenay"   , 31:"US Ivry - Orme au Chat" , 32:"US Métro"  ,
                      33:"USMA", 34:"Vertical 12", 35:"Vertical Maubuée", 36:"Villejuif Altitude" 
                       
                        }




competition_status_draft = 'draft'
competition_status_published = 'published'
competition_status_open = 'open'
competition_status_inprogress = 'in_progress'
competition_status_scoring = 'scoring'
competition_status_closed = 'closed'
competition_status_archived = 'archived'
competition_status_cancelled = 'cancelled'
MAX_EVENTS = 5

# statuses stored as integers before they became words
legacy_competition_status = {0: competition_status_draft, 1: competition_status_open, 2: competition_status_inprogress,
                             3: competition_status_scoring, 4: competition_status_closed, 5: competition_status_archived}


def _is_scored(competition):
    return competition.get('calc_type') not in (None, 'none')


def _takes_registrations(competition):
    return competition.get('registration_mode') != registration_mode_none


# what each status allows; 'applies' decides whether the status is offered for a given event
STATUS_RULES = {
    competition_status_draft:       {'register': False, 'enter_routes': False, 'results': False, 'locked': False},
    competition_status_published:   {'register': False, 'enter_routes': False, 'results': False, 'locked': False},
    competition_status_open:        {'register': True,  'enter_routes': False, 'results': False, 'locked': False, 'applies': _takes_registrations},
    competition_status_inprogress:  {'register': True,  'enter_routes': True,  'results': False, 'locked': False, 'applies': _is_scored},
    competition_status_scoring:     {'register': True,  'enter_routes': True,  'results': True,  'locked': False, 'applies': _is_scored},
    competition_status_closed:      {'register': False, 'enter_routes': False, 'results': True,  'locked': True},
    competition_status_archived:    {'register': False, 'enter_routes': False, 'results': True,  'locked': True},
    competition_status_cancelled:   {'register': False, 'enter_routes': False, 'results': False, 'locked': True},
}

# only site admins can move a competition out of these
admin_only_statuses_to_leave = [competition_status_closed, competition_status_archived]

competition_status = {status: status for status in STATUS_RULES}


def status_allows(competition, capability):
    if competition is None:
        return False
    return STATUS_RULES.get(competition.get('status'), {}).get(capability, False)


def get_allowed_statuses(competition):
    current = competition.get('status')
    return [status for status, rule in STATUS_RULES.items()
            if status == current or rule.get('applies', lambda c: True)(competition)]


# returns an error message or '' if the status change is allowed
def status_change_error(user, competition, new_status):
    if new_status not in get_allowed_statuses(competition):
        return 'Status ' + str(new_status) + ' is not allowed for this competition'
    current = competition.get('status')
    if current in admin_only_statuses_to_leave and new_status != current and not User.is_admin(user):
        return 'Only an administrator can change the status of a ' + current + ' competition'
    return ''


FSGT_COMPETITION_AUTREMENT_IDF = 'fsgt_competition_autrement_idf'

# how people sign up
registration_mode_none = 'none'
registration_mode_open = 'open'
registration_modes = [registration_mode_none, registration_mode_open]

# who may take part
audience_public = 'public'
audience_club = 'club'
audience_fsgt = 'fsgt'


# each audience returns an error code or '' when the registrant may register
def _audience_check_public(competition, registrant, gymid):
    return ''


def _audience_check_club(competition, registrant, gymid):
    if gymid is None or gymid != competition.get('gym_id'):
        return 'error5330'
    return ''


def _audience_check_fsgt(competition, registrant, gymid):
    # all users are assumed to be FSGT members for now
    return ''


audiences = {
    audience_public: _audience_check_public,
    audience_club: _audience_check_club,
    audience_fsgt: _audience_check_fsgt,
}


def registration_error(competition, registrant, gymid):
    if not _takes_registrations(competition):
        return 'error5329'
    check = audiences.get(competition.get('audience'), _audience_check_public)
    return check(competition, registrant, gymid)


def get_strategy(competition):
    return CalculationStrategy.create_strategy(competition.get('calc_type'))


# menu pages of a competition; only calc_type and registration_mode decide them
def get_competition_pages(competition):
    pages = ['details']
    if _takes_registrations(competition):
        pages += ['register', 'climbers']
    pages += get_strategy(competition).scoring_pages
    return pages + ['contact', 'admin']


def has_page(competition, page):
    return competition is not None and page in get_competition_pages(competition)


# returns an error message or '' if calc_type, registration_mode, audience and gym can be combined
def settings_error(calc_type, registration_mode, audience, gym_id):
    if registration_mode not in registration_modes:
        return 'Unknown registration mode'
    if audience not in audiences:
        return 'Unknown audience'
    if calc_type != 'none' and registration_mode == registration_mode_none:
        return 'A scored competition needs registration'
    if audience == audience_club and not gym_id:
        return 'A club-only event needs a gym'
    return ''


# strategies offered when creating or editing a competition; older ones only stay on old competitions
creatable_calc_types = [CalculationStrategyFsgt2.name, 'none']

# calc_type can only be changed before registration opens
calc_type_editable_statuses = [competition_status_draft, competition_status_published]


user_roles = ["none", "judge", "competitor", "admin"]

supported_languages = {"en_US":"English","fr_FR":"Francais","pl_PL":"Polski"}
first_default_language = "fr_FR"

competition_type_adult = "adult" 
competition_type_ado = "ado" 

competition_types = {"adult":competition_type_adult, "ado":competition_type_ado,}

gym_status = {"created":0, "confirmed":1, "active":3, "inactive":4, "deleted":5}

categories = {0:"Category 0",
              1:"Category 1",
              2: "Category 2"}


class _ReferenceData(dict):
    """Shared reference data where 'current_language' is stored per request (flask.g).

    The module-level dict is shared by all concurrent requests (gevent workers), so a
    process-wide 'current_language' let one user's request render in another user's language.
    Outside a request context the process-wide default is used.
    """
    _PER_REQUEST_KEY = 'current_language'

    def __getitem__(self, key):
        if key == self._PER_REQUEST_KEY and has_request_context():
            value = g.get('current_language')
            if value is not None:
                return value
        return super().__getitem__(key)

    def get(self, key, default=None):
        try:
            return self[key]
        except KeyError:
            return default

    def __setitem__(self, key, value):
        if key == self._PER_REQUEST_KEY and has_request_context():
            g.current_language = value
            return
        super().__setitem__(key, value)


reference_data = _ReferenceData({ "categories":categories,# "categories_ado":categories_ado,
                   "clubs":clubs, "competition_status": competition_status, "colors_fr":colors,
                  "supported_languages":supported_languages, "route_finish_status": activities_db.route_finish_status,
                  "competition_types":competition_types, "gym_status":gym_status,
                  "registration_modes": registration_modes,
                  "audiences": list(audiences),
                  "calc_types": creatable_calc_types})


from src.email_sender import EmailSender

# Initialize EmailSender with necessary configurations
email_sender = EmailSender(
    reference_data=reference_data
)


# called from skala_api; no permission checks are performed here
# gym_id is empty when the event is not organized by a club
def create_event(added_by, name, date, calc_type, max_participants, competition_type, instructions,
                 gym_id=None, routesid=None, region=None, series_key=None,
                 registration_mode=registration_mode_open, audience=audience_public):
    if calc_type not in creatable_calc_types:
        raise ValueError('Unknown calculation strategy')

    error = settings_error(calc_type, registration_mode, audience, gym_id)
    if error:
        raise ValueError(error)

    gym = None
    if gym_id:
        gym = get_gym(gym_id)
        if gym is None:
            raise ValueError('Gym not found')

    routes = []
    uses_routes = get_strategy({'calc_type': calc_type}).uses_routes
    if uses_routes and not routesid and gym is not None:
        routesid = gym.get('routesid')
    if uses_routes and not routesid:
        raise ValueError('Routes are required for a scored competition')
    if routesid:
        if gym is None:
            raise ValueError('Routes require a gym')
        routes_gym = skala_db.get_gym_by_routes_id(routesid)
        routeset = skala_db.get_routes_by_id(routesid)
        if routes_gym is None or routes_gym.get('id') != gym_id or not routeset:
            raise ValueError('Routes not found for this gym')
        routes = routeset.get('routes')

    if max_participants is None:
        max_participants = 80

    compId = str(uuid.uuid4().hex)
    competition = {
        "id": compId, "name": name, "date": date,
        "gym": gym['name'] if gym else '', "gym_id": gym_id or None,
        "routesid": routesid or None,
        "max_participants": max_participants,
        "results": copy.deepcopy(CalculationStrategy.emptyResults),
        "calc_type": calc_type,
        "competition_type": competition_type,
        "instructions": instructions,
        "added_by": added_by,
        "status": competition_status_draft,
        "region": region or None,
        "series_key": series_key or None,
        "registration_mode": registration_mode,
        "audience": audience,
        "routes": routes,
        "climbers": {}}

    with sql_lock:
        skala_db._add_competition(compId, competition)

    return compId


# also used to update max_participants
def update_competition_details(competition, name, date, instructions):
    competition['name']=name
    competition['date'] = date
    competition['instructions'] = instructions

    _update_competition(competition['id'], competition)
    return competition
    

def _natural_key(value):
    return [(0, int(part), '') if part.isdigit() else (1, 0, part.lower())
            for part in re.split(r'(\d+)', str(value or '')) if part != '']


def _routenum_key(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0


# natural line order ("10" after "9"), then gym routenum - same order as the route editors
def _route_line_order_key(route):
    return (_natural_key(route.get('line')), _routenum_key(route.get('gym_routenum', route.get('routenum'))))


_route_compare_fields = ('line', 'grade', 'name', 'color1', 'color_modifier', 'color_img', 'openedby', 'opendate', 'notes')


# ignores legacy/derived fields (colorfr, routenum) and color2 unless the route is marbled
def _route_differs(gym_route, comp_route):
    fields = list(_route_compare_fields)
    if gym_route.get('color_modifier') == 'marble' or comp_route.get('color_modifier') == 'marble':
        fields.append('color2')
    return any(str(gym_route.get(k) or '').lower() != str(comp_route.get(k) or '').lower() for k in fields)


# matches each gym route with a route of the competition snapshot by route id
# returns one list for the competition routes editor: competition routes in competition order, gym routes
# not in the competition merged in by gym line order; selecting rows in this order keeps the numbering
# competition routes no longer in the gym routeset are included in place with 'missing': True
# 'key' identifies a row when saving a selection
def correlate_competition_routes(competition, gym_routes):
    comp_routes = competition.get('routes') or []
    comp_index = {id(r): i for i, r in enumerate(comp_routes)}
    comp_by_id = {str(r.get('id')): r for r in comp_routes if r.get('id')}

    gym_sorted = sorted(gym_routes or [], key=_route_line_order_key)
    # routes are matched only by id: line/grade/colour get reused when a wall is reset
    matches = {}
    matched = set()
    for idx, gym_route in enumerate(gym_sorted):
        comp_route = comp_by_id.get(str(gym_route.get('id'))) if gym_route.get('id') else None
        if comp_route is not None and id(comp_route) not in matched:
            matches[idx] = comp_route
            matched.add(id(comp_route))

    keys = set()

    def unique_key(key):
        base, n = key, 1
        while key in keys:
            n += 1
            key = base + '#' + str(n)
        keys.add(key)
        return key

    annotated = []
    for idx, gym_route in enumerate(gym_sorted):
        comp_route = matches.get(idx)
        annotated.append({
            'key': unique_key(str(gym_route.get('id')) if gym_route.get('id') else 'gym:' + str(gym_route.get('routenum'))),
            'route': gym_route,
            'in_competition': comp_route is not None,
            'competition_index': comp_index[id(comp_route)] if comp_route is not None else None,
            'missing': False,
            'competition_routenum': comp_route.get('routenum') if comp_route is not None else None,
            'changed': comp_route is not None and _route_differs(gym_route, comp_route),
        })

    for comp_route in comp_routes:
        if id(comp_route) in matched:
            continue
        annotated.append({
            'key': unique_key('competition:' + (str(comp_route.get('id')) if comp_route.get('id') else str(comp_route.get('routenum')))),
            'route': comp_route,
            'in_competition': True,
            'competition_index': comp_index[id(comp_route)],
            'missing': True,
            'competition_routenum': comp_route.get('routenum'),
            'changed': False,
        })

    # competition routes keep the competition order (download_tiles / routes entry order) even when the gym
    # routeset was renumbered or reordered; gym routes not in the competition go right after their nearest
    # preceding gym route that is in the competition (or first when there is none)
    by_comp_index = {row['competition_index']: row for row in annotated if row['in_competition']}
    leading = []
    following = {}
    anchor = None
    for row in annotated:
        if row['missing']:
            continue
        if row['in_competition']:
            anchor = row['competition_index']
        elif anchor is None:
            leading.append(row)
        else:
            following.setdefault(anchor, []).append(row)

    ordered = list(leading)
    for comp_idx in sorted(by_comp_index):
        ordered.append(by_comp_index[comp_idx])
        ordered.extend(following.get(comp_idx, []))
    # 'available': the route is on the wall on the competition date (single rule used by the editor);
    # unavailable routes cannot be picked, but routes already in the competition stay listed (with a warning)
    # so they are never dropped silently; missing routes were deleted from the gym, their date is unknown
    for row in ordered:
        row['available'] = not row['missing'] and _route_available_on(row['route'], competition.get('date'))
    ordered = [row for row in ordered if row['in_competition'] or row['available']]
    return {'routes': ordered}


# a gym route is available on a date (YYYY-MM-DD) unless it was removed before that date
# without a competition date only current (not removed) routes are available
def _route_available_on(route, date):
    if not route.get('removed'):
        return True
    removed_date = str(route.get('removed_date') or '')[:10]
    date = str(date or '')[:10]
    return bool(removed_date and date and removed_date >= date)


# the route set a competition picks its routes from: its own, else the gym default
def get_competition_routesid(competition, gym):
    routesid = competition.get('routesid')
    if routesid and skala_db.get_routes_by_id(routesid):
        return routesid
    return (gym or {}).get('routesid')


def competition_has_results(competition):
    return any((climber or {}).get('routesClimbed') for climber in (competition.get('climbers') or {}).values())


# replaces the competition routes with the selected routes of a gym routeset
# route_ids are row keys from correlate_competition_routes; gym routes are copied from the gym
# (gym routenum kept as gym_routenum), routes no longer in the gym are kept from the competition snapshot
# all selected routes are numbered 1..K in line order
# returns {'conflicts': [...]} without saving when already ticked route numbers would point at
# a different route or disappear, unless force is True
def set_competition_route_selection(competition_id, routesid, route_ids, force=False):
    if not routesid:
        raise ValueError('routesid is required')
    route_ids = [str(r) for r in (route_ids or [])]
    if len(route_ids) == 0:
        raise ValueError('Select at least one route')

    with sql_lock:
        competition = get_competition(competition_id)
        if competition is None:
            raise ValueError('Competition not found')

        routes_gym = skala_db.get_gym_by_routes_id(routesid)
        routeset = skala_db.get_routes_by_id(routesid)
        if not routeset or routes_gym is None or routes_gym.get('id') != competition.get('gym_id'):
            raise ValueError('Routes not found for this gym')

        selected_ids = set(route_ids)
        selected = []
        selected_origin = []
        for row in correlate_competition_routes(competition, routeset.get('routes') or [])['routes']:
            if row['key'] not in selected_ids:
                continue
            route = copy.deepcopy(row['route'])
            # gym lifecycle flags do not belong in the competition copy (would hide the route if filtered)
            route.pop('removed', None)
            route.pop('removed_date', None)
            route.pop('takedown_planned', None)
            if not row['missing']:
                route['gym_routenum'] = route.get('routenum')
            selected.append(route)
            selected_origin.append(row['competition_index'])
        if len(selected) == 0:
            raise ValueError('Selected routes not found in the routeset')

        for idx, route in enumerate(selected):
            route['routenum'] = idx + 1

        # a ticked number is safe when its new route is the same competition route it pointed at before
        old_routes = competition.get('routes') or []
        old_by_num = {str(r.get('routenum')): (i, r) for i, r in enumerate(old_routes)}
        new_by_num = {str(r.get('routenum')): (selected_origin[i], r) for i, r in enumerate(selected)}
        conflicts = {}
        for climber in (competition.get('climbers') or {}).values():
            for num in (climber or {}).get('routesClimbed') or []:
                key = str(num)
                old_index, old = old_by_num.get(key, (None, None))
                new_origin, new = new_by_num.get(key, (None, None))
                if old is None and new is None:
                    continue
                if old is not None and new is not None and new_origin == old_index:
                    continue
                conflict = conflicts.setdefault(key, {'routenum': num, 'old': old, 'new': new, 'climbers': 0})
                conflict['climbers'] += 1

        conflicts = sorted(conflicts.values(), key=lambda c: _routenum_key(c['routenum']))
        if conflicts and not force:
            return {'conflicts': conflicts}

        competition['routesid'] = routesid
        competition['routes'] = selected
        setRoutesClimbed2(competition)
        _update_competition(competition['id'], competition)

    return {'competition': competition, 'conflicts': conflicts}




# add or register climber to a competition
# this finds the competition by its ID and adds the climber to it and saves it back to db
# no more anonymous climbers so climberid is required
def addClimber(climberId, competitionId, email, name, firstname, lastname, club_name, gymid, sex, category):
    logging.info("adding climber to competition "+str(climberId))
    if email is None:
        raise ValueError('Email cannot be None')
    email = email.lower()
    if climberId is None:
        raise ValueError('Climber ID cannot be None')

    if category is not None:
        try:
            category = int(category)
        except:
            raise ValueError('category must be an integer')

    if sex == 'm' or sex == 'M':
        sex = 'M'
    elif sex == 'f' or sex == 'F':
        sex = 'F'
    else:
        raise ValueError('Only valid values are mfMF')

    try:
        sql_lock.acquire()

        competition = get_competition(competitionId)

        climbers = competition['climbers']
        #logging.info(climbers)

        # Check if this specific climber ID is already registered
        if climberId in climbers:
            raise ValueError('User with id '+climberId+' already registered')

        # Check email duplicates only for non-supervised accounts
        # (supervised dependents share the guardian's email)
        # not sure if this is needed since we check that climber id is not already registered 
        for cid in climbers:
            existing = climbers.get(cid)
            if existing.get('email', '').lower() == email.lower() and cid != climberId:
                # Allow same email if one is a supervised dependent (different climberId)
                # Only block if both are the same person (same email, not a dependent scenario)
                existing_is_supervised = skala_db.get_user(cid)
                if existing_is_supervised is None or existing_is_supervised.get('account_type') != 'supervised':
                    new_is_supervised = skala_db.get_user(climberId)
                    if new_is_supervised is None or new_is_supervised.get('account_type') != 'supervised':
                        raise ValueError('User with email '+email+' already registered')

        climbers[climberId] = {
            "id":climberId, "email":email, "name":name, "firstname":firstname, "lastname":lastname,
            "club" :club_name, 
            "gymid": gymid, 
            "sex":sex, "category":category, 
            "score":0, "rank":0,
            "registration_timestamp": datetime.now().isoformat(),
            "routesClimbed":[], 
            "routesClimbed2":[]
     }

        #logging.info(competition)
        
        _update_competition(competitionId, competition)
    except Exception as e:
        logging.error(f'Error adding climber to the competition {email}: {str(e)}')
        raise
    finally:
        sql_lock.release()

    return climbers[climberId]



def get_category_from_dob(dob, competition_date, competition_type, calc_type):
    if dob is None:
        return -1
    dob_dt = datetime.strptime(dob, "%Y-%m-%d")
    competition_dt = datetime.strptime(competition_date, "%Y-%m-%d")
    
    # Calculate age as of August 31st of the season start year
    # Season runs Sep-Jun, so if competition is Jan-Aug, use previous year's Aug 31
    if competition_dt.month < 9:  # January to August
        reference_year = competition_dt.year - 1
    else:  # September to December
        reference_year = competition_dt.year
    
    august_31st = datetime(reference_year, 8, 31)
    age = august_31st.year - dob_dt.year - ((august_31st.month, august_31st.day) < (dob_dt.month, dob_dt.day))

    if age < 12:
        return -1

    if competition_type == competition_type_ado:
        if age > 17:
            return -1
    elif age < 18:
        return -1

    return CalculationStrategy.create_strategy(calc_type).get_age_category(age, competition_type)



# remove or unregister climber from a competition
# only possible if competition is not started yet
def removeClimber(climberId, competitionId):
    try:
        sql_lock.acquire()
        competition = get_competition(competitionId)
        
        climbers = competition['climbers']
        
        if climberId not in climbers:
            raise ValueError('Cannot remove climber, not registered')

        del climbers[climberId]
        competition = _update_competition(competitionId, competition)
        return competition
    finally:
        sql_lock.release()


# sort climbers by registration date and puts them on waiting list if needed
# based on max participants
# if registration date is missing, assume the current list order is the registration order
def _recalculate_waiting_list(competition):   
    climbers = competition['climbers']
    # sort climbers by registration date
    #sorted_climbers = sorted(climbers.items(), key=lambda x: x[1].get('registration_timestamp'))
    for index, (climberId, climberData) in enumerate(climbers.items()):
        if index >= int(competition.get('max_participants', 0)):
            climbers[climberId]['registration_status'] = 'waiting'
        else:
            climbers[climberId]['registration_status'] = 'registered'
    return competition


def get_climber_json(climberId, email, name, firstname, lastname, club, sex, category=0):
    climber_json = {"id": climberId, "email": email, "name": name, "firstname": firstname, "lastname": lastname,
                           "club": club, "sex": sex, "category": category, "routesClimbed": [], "score": 0, "rank": 0}


def setClimberPresence(competitionId, climberId, present=True ):
    try:
        sql_lock.acquire()

        comp = get_competition(competitionId)
        climber = comp['climbers'][climberId]
        if climber is None:
            return

        climber['present'] = present
        _update_competition(competitionId, comp)
    finally:
        sql_lock.release()
    return comp



def getCompetitions():
    return get_all_competitions()


def getClimber(competitionId, climberId):
    comp = get_competition(competitionId)
    return comp['climbers'][climberId]


def getFlatCompetition(competitionId):
    print("retreiving flat competition " + str(competitionId))
    competition = get_competition(competitionId)

    for climberid in competition['climbers']:
        data = competition['climbers'][climberid]
        for i in range(100):
            if (i in competition['climbers'][climberid]['routesClimbed']):
                data['r' + str(i)] = 1
            else:
                data['r' + str(i)] = 0
    return competition


def getCompetition(competitionId):
    
    return get_competition(competitionId)
 

def addRouteClimbed(competitionId, climberId, routeNumber):
    #print(comps)
    #comp = comps[competitionId]
    try:
        sql_lock.acquire()

        comp = get_competition(competitionId)
        climber = comp['climbers'][climberId]
        if climber is None:
            return

        routes_climbed = climber['routesClimbed']
        #print (routes_climbed)
        routes_climbed.append(routeNumber)
        _update_competition(competitionId, comp)
    finally:
        sql_lock.release()
    return comp


# update each climber with routes they climbed
# the routes array is made of up the same entries as routes in gym
# routesClimbed2 is calculated from routes object set on competition (not from db based on routesid)
# returns the competition
# no db update
def setRoutesClimbed2(competition):
    if competition.get('routes') is None or competition.get('routesid') is None:
        raise ValueError('Routes on competition not found')
    
    for climber in competition['climbers']:
        climber = competition['climbers'][climber]
        climber['routesClimbed2'] = []
     
        if climber is None:
            return
        climber['routesClimbed2'] = []
        for route in climber['routesClimbed']:
            if competition.get('routes') is not None:
                for route2 in competition['routes']:
                    if str(route2.get('routenum')) == str(route):
                        climber['routesClimbed2'].append(route2)

    return competition
    


# update climber with a list of routes they climbed
# the list is a list of route numbers so the lowest number is 1 (not 0)
def setRoutesClimbed(competitionId, climberId, routeList):
    try:
        sql_lock.acquire()

        comp = get_competition(competitionId)

        climber = comp['climbers'][climberId]

        if climber is None:
            return
        climber['routesClimbed'] = []
        for route in routeList:
            routes_climbed = climber['routesClimbed']
            #print(routes_climbed)
            routes_climbed.append(route)
        setRoutesClimbed2(comp)
        comp = recalculate(competitionId, comp)
        comp = _update_competition(competitionId, comp)
    finally:
        sql_lock.release()
        return comp


def update_competition(competitionId, competition):
    _update_competition(competitionId, competition)


# check and remove (this is part of CalculationStrategy) 
def get_route_repeats(sex, comp):
    # Use resolved strategy
    # Prefer slug in `calc_type`; fall back to legacy `calc_type`
    key = comp.get('calc_type')
    strategy = CalculationStrategy.create_strategy(key)
    return strategy._getRouteRepeats(sex, comp)


def recalculate(competitionId, comp=None):
    #logging.info('calculating...')
    try:
        sql_lock.acquire()
        if comp is None:
            comp = get_competition(competitionId)
            if comp is None:
                return
        
        # Resolve calculation strategy via registry (supports legacy ints and slugs)
        key = comp.get('calc_type')
        strategy = CalculationStrategy.create_strategy(key)

        # Use the strategy to recalculate the competition
        strategy.recalculate(comp)
        if comp is None:
            comp = _update_competition(competitionId, comp)
    finally:
        sql_lock.release()

    return comp


# seasons run from September 1st to August 31st and are named 'YYYY-YYYY'
def season_of(date_str):
    d = datetime.strptime(date_str, '%Y-%m-%d')
    start_year = d.year if d.month >= 9 else d.year - 1
    return f'{start_year}-{start_year + 1}'


def season_range(season):
    parts = season.split('-') if isinstance(season, str) else []
    if len(parts) != 2 or not all(p.isdigit() and len(p) == 4 for p in parts) or int(parts[1]) != int(parts[0]) + 1:
        raise ValueError('Invalid season ' + str(season) + ', expected YYYY-YYYY')
    return f'{parts[0]}-09-01', f'{parts[1]}-08-31'


def _counts_for_rankings(competition):
    return bool(competition.get('series_key')) and _is_scored(competition) and status_allows(competition, 'results')


# rankings that can be computed: one per (series_key, season, competition_type, calc_type)
def list_available_rankings():
    groups = set()
    for comp in skala_db.get_competitions_filtered().values():
        if _counts_for_rankings(comp):
            groups.add((comp['series_key'], season_of(comp['date']), comp.get('competition_type'), comp['calc_type']))

    type_order = list(competition_types.values())
    groups = sorted(groups, key=lambda g: (g[0], type_order.index(g[2]) if g[2] in type_order else len(type_order), g[3]))
    groups = sorted(groups, key=lambda g: g[1], reverse=True)
    return [dict(zip(('series_key', 'season', 'competition_type', 'calc_type'), g)) for g in groups]


# normalized so that accents, case and swapped first/last names identify the same climber across competitions
def make_name_key(firstname, lastname):
    def normalize(s):
        s = (s or '').strip().upper()
        return ''.join(c for c in unicodedata.normalize('NFD', s) if unicodedata.category(c) != 'Mn')
    parts = sorted([normalize(firstname), normalize(lastname)])
    return f"{parts[0]}|{parts[1]}"


def _club_ranking_key(climber):
    gymid = climber.get('gymid')
    if gymid and gymid not in (-1, '-1', 'other'):
        return ('gymid', gymid)
    return ('club', (climber.get('club') or '').strip())


def _assign_points_ranks(rows, points_key):
    previous_points = None
    rank = 0
    for position, row in enumerate(rows, start=1):
        if row[points_key] != previous_points:
            rank = position
            previous_points = row[points_key]
        row['rank'] = rank


# FSGT rules: top 30 of each category score 30..1 points, best 5 results count, equal totals share ranks;
# clubs get 1 point per participant plus 5..1 for top 5 places in each category
def compute_series_rankings(series_key, season, competition_type, calc_type):
    date_from, date_to = season_range(season)
    comps = skala_db.get_competitions_filtered(date_from=date_from, date_to=date_to, series_key=series_key,
                                               competition_type=competition_type, calc_type=calc_type)
    season_competitions = [comp_id for comp_id, comp in comps.items() if _counts_for_rankings(comp)]

    participant_results = {}
    for comp_id in season_competitions:
        competition = recalculate(comp_id, comps[comp_id])
        if not competition:
            continue

        for category_key, climbers_list in get_sorted_rankings(competition).items():
            # F, M and A are not age categories; club holds club totals
            if category_key in ['F', 'M', 'A', 'club']:
                continue

            for idx, climber in enumerate(climbers_list):
                rank = idx + 1
                name_key = make_name_key(climber.get('firstname', ''), climber.get('lastname', ''))
                points = max(0, 31 - rank)

                if name_key not in participant_results:
                    participant_results[name_key] = {
                        'category': category_key,
                        'club': climber.get('club', ''),
                        'gymid': climber.get('gymid', ''),
                        'sex': climber.get('sex', ''),
                        'firstname': climber.get('firstname', ''),
                        'lastname': climber.get('lastname', ''),
                        'results': []
                    }
                participant_results[name_key]['results'].append({'comp_id': comp_id, 'rank': rank, 'points': points})

    gender_category_rankings = {
        'M': {'0M': [], '1M': [], '2M': []},
        'F': {'0F': [], '1F': [], '2F': []}
    }

    for name_key, data in participant_results.items():
        category = data['category']
        sex = data['sex']
        results_to_count = min(5, len(data['results']))
        best_results = sorted(data['results'], key=lambda x: x['points'], reverse=True)[:results_to_count]

        if sex in gender_category_rankings and category in gender_category_rankings[sex]:
            gender_category_rankings[sex][category].append({
                'name_key': name_key,
                'firstname': data['firstname'],
                'lastname': data['lastname'],
                'club': data['club'],
                'gymid': data['gymid'],
                'sex': sex,
                'category': category,
                'calc_type': calc_type,
                'total_points': sum(r['points'] for r in best_results),
                'participations': len(data['results']),
                'results_counted': results_to_count,
                'best_results': best_results
            })
        else:
            logging.warning(f"Skipping climber {name_key}: sex={sex}, category={category} - not in expected structure")

    for gender in list(gender_category_rankings):
        for category in list(gender_category_rankings[gender]):
            climbers = gender_category_rankings[gender][category]
            if not climbers:
                del gender_category_rankings[gender][category]
                continue
            climbers.sort(key=lambda x: (x['total_points'], x['participations']), reverse=True)
            _assign_points_ranks(climbers, 'total_points')
        if not gender_category_rankings[gender]:
            del gender_category_rankings[gender]

    club_scores = {}
    club_participants = {}
    for gender in gender_category_rankings:
        for climbers in gender_category_rankings[gender].values():
            for climber in climbers:
                club = (climber['club'] or '').strip()
                if not club:
                    continue
                club_key = _club_ranking_key(climber)
                if club_key not in club_scores:
                    club_scores[club_key] = {'club': club, 'gymid': climber.get('gymid', ''), 'points': 0,
                                         'participants_m': 0, 'participants_f': 0, 'total_participants': 0}
                    club_participants[club_key] = set()

                if climber['name_key'] not in club_participants[club_key]:
                    club_participants[club_key].add(climber['name_key'])
                    club_scores[club_key]['points'] += 1
                    club_scores[club_key]['total_participants'] += 1
                    club_scores[club_key]['participants_f' if climber['sex'] == 'F' else 'participants_m'] += 1

                if climber['rank'] <= 5:
                    club_scores[club_key]['points'] += 6 - climber['rank']

    club_rankings = sorted(club_scores.values(),
                           key=lambda x: (x['points'], x['total_participants'], x['participants_f']),
                           reverse=True)
    _assign_points_ranks(club_rankings, 'points')

    competitors_m = sum(len(c) for c in gender_category_rankings.get('M', {}).values())
    competitors_f = sum(len(c) for c in gender_category_rankings.get('F', {}).values())

    return {
        'series_key': series_key,
        'season': season,
        'competition_type': competition_type,
        'calc_type': calc_type,
        'competitions_count': len(season_competitions),
        'competitors_total': competitors_m + competitors_f,
        'competitors_m': competitors_m,
        'competitors_f': competitors_f,
        'competitions': season_competitions,
        'individual': gender_category_rankings,
        'club': club_rankings
    }


# returns sorted arrays based on rank
def get_sorted_rankings(competition):
    
    
    rankings = {}
    rankings['F'] = [] # only used for FSGT0
    rankings['M'] = [] # only used for FSGT0
    rankings['0F'] = []
    rankings['1F'] = []
    rankings['2F'] = []
    rankings['0M'] = []
    rankings['1M'] = []
    rankings['2M'] = []
    rankings['A'] = [] # replaces M and F rankings after men's and women's points were combined in FSGT1
    #rankings['club'] = []

    # scratch first
    for climberid in competition.get('climbers'):
        climber = competition.get('climbers').get(climberid)
        rank = int(climber['rank'])
        #rankings[climber['sex']].insert(rank-1, climber)

    # sort by awayPoints, then position; note the lambda uses a tuple
    a = competition.get('climbers').values()
    #clubs = set(competition.get('climbers')[k]['category'])

    clubs = {}
    for climber in competition['climbers'].values():
        club_key = _club_ranking_key(climber)
        if club_key not in clubs:
            clubs[club_key] = {'name': (climber.get('club') or '').strip(),
                               'M': 0, 'F': 0, 'MC': 0, 'FC': 0, 'TOTAL': 0}

    # do not generate rankings for all users together for the fsgt0 calculation
    # because in fsgt0 points for each route are divided separately by men and woman
    # so it does not make sense to rank them together
    # Only build the 'A' ranking when strategy is not fsgt0 (sex-separated)
    if CalculationStrategyFsgt0.name != CalculationStrategy.normalize_strategy_key(competition.get('calc_type')):
        for itemid in sorted(competition.get('climbers'),
                         key=lambda k: (competition.get('climbers')[k]['score']),
                         reverse=True):
            climber = competition.get('climbers').get(itemid)
            rankings['A'].append(climber)


    for itemid in sorted(competition.get('climbers'),
                         key=lambda k: (competition.get('climbers')[k]['sex'], competition.get('climbers')[k]['score']),
                         reverse=True):
        climber = competition.get('climbers').get(itemid)
        rankings[climber['sex']].append(climber)

    for itemid in sorted(competition.get('climbers'),
                         key=lambda k: (competition.get('climbers')[k]['sex'], competition.get('climbers')[k]['category'], competition.get('climbers')[k]['score']),
                         reverse=True):
        climber = competition.get('climbers').get(itemid)
        catcode = str(climber['category'])+str(climber['sex'])
        rankings[catcode].append(climber)
        sex = climber['sex']
        classement = len(rankings[catcode])

        if climber['score']==0:
            continue
        # add one point for each climber
        club_key = _club_ranking_key(climber)
        points = clubs[club_key][sex]
        clubs[club_key][sex] = points + 1

        if classement<6:
            points = clubs[club_key][sex+"C"]
            clubs[club_key][sex+"C"] = points + 6 - classement

    for clubname in clubs:
        total = clubs[clubname]['M']+clubs[clubname]['F']+clubs[clubname]['MC']+clubs[clubname]['FC']
        clubs[clubname]['TOTAL'] = total

    sortedclubs = []
    for club in sorted(clubs, key=lambda x:(clubs[x]['TOTAL'], clubs[x]['F']+clubs[x]['M'], clubs[x]['F']),reverse=True):
        if clubs[club]['name'] in ['other','Autre club non répertorié']:
            continue
        sortedclubs.append(clubs[club])
    _assign_points_ranks(sortedclubs, 'TOTAL')

    rankings['club']=sortedclubs
    return rankings


def calculate_score(grades):
    points_per_grade = {
        '1': 1,
        '2': 4,
        '3': 16,
        '4a': 64,
        '4b': 256,
        '4c': 1024,
        '5a': 4096,
        '5a+': 8096,
        '5b': 16384,
        '5b+': 32384,
        '5c': 65536,
        '5c+': 125384,
        '6a': 262144,
        '6a+': 524288,
        '6b': 1048576,
        '6b+': 2097152,
        '6c': 4194304,
        '6c+': 8388608,
        '7a': 16777216,
        '7a+': 33554432,
        '7b': 67108864,
        '7b+': 134217728,
        '7c': 268435456,
        '7c+': 536870912,
        '8a': 1073741824,
        '8a+': 2147483648,
        '8b': 4294967296,
        '8b+': 8589934592,
        '8c': 17179869184,
        '8c+': 34359738368,
        '9a': 68719476736,
        '9a+': 137438953472,
        '9b': 274877906944,
        '9b+': 549755813888,
        '9c': 1099511627776
    }
    
    score = 0
    for i, grade in enumerate(grades):
        if grade in points_per_grade:
            points = points_per_grade[grade]
            if i > 0 and grades[i-1].endswith('+'):
                points /= 2
            score += points
    
    return score



def test_calcul():
    test_data = []
    test_data.append(['6a','2'])
    test_data.append(['4a','4b','5a','2'])
    test_data.append(['4a','4b','5a'])
    test_data.append(['4a','4b','6a','5a','2'])
    test_data.append(['4a','4b','6a','5b','2'])
    test_data.append(['4a','4b','6a','5a','7a'])

    


def avg(grades):
    # create a dictionary to convert grades to numbers
    grade_dict2 = {"1": 0, "2": 1, "3": 2, "4a": 3, "4b": 4, "4c": 5, "5a": 6, "5b": 7, "5c": 8, "6a": 9,
                  "6a+": 10, "6b": 11, "6b+": 12, "6c": 13, "6c+": 14, "7a": 15, "7a+": 16, "7b": 17, 
                  "7b+": 18, "7c": 19, "7c+": 20, "8a": 21, "8a+": 22, "8b": 23, "8b+": 24, "8c": 25, 
                  "8c+": 26, "9a": 27, "9a+": 28, "9b": 29, "9b+": 30, "9c": 31}
    grade_dict = {'1': 1, '2': 2, '3': 3, '4a': 4.1, '4b': 4.4, '4c': 4.7,
                    '5a': 5.2, '5b': 5.5, '5c': 5.8, '6a': 6.1, '6a+': 6.2, 
                    '6b': 6.4, '6b+': 6.5, '6c': 6.7, '6c+': 6.8, '7a': 7.1,
                    '7a+': 7.2, '7b': 7.4, '7b+': 7.5, '7c': 7.7, '7c+': 7.8,
                    '8a': 8.1, '8a+': 8.2, '8b': 8.4, '8b+': 8.5, '8c': 8.7, '8c+': 8.8,
                    '9a': 9.1, '9a+': 9.2, '9b': 9.5, '9b+': 9.6, '9c': 9.9}

    # convert grades to numbers
    nums = [grade_dict[g] for g in grades]
    # calculate the average number
    avg_num = sum(nums) / len(nums)
    avg_grade = ""

    # Convert the grades to numerical values and calculate the mean
    grade_sum = sum([grade_dict[grade] for grade in grades])
    mean_num = grade_sum / len(grades)
    mean_grade=''
    # convert the average number back to a grade
    for g, n in grade_dict.items():
        if n == round(avg_num):
            avg_grade= g
        if n == round(mean_num):
            mean_grade= g


    return {'avg':avg_grade,'avg_num':avg_num, 'mean':mean_grade, 'mean_num':mean_num}


def mean_climbing_grade(grades):
    # Define a dictionary to map the letter grades to numerical values
    grade_values = {'1': 1, '2': 2, '3': 3, '4a': 4.1, '4b': 4.4, '4c': 4.7,
                    '5a': 5.2, '5b': 5.5, '5c': 5.8, '6a': 6.1, '6a+': 6.2, 
                    '6b': 6.4, '6b+': 6.5, '6c': 6.7, '6c+': 6.8, '7a': 7.1,
                    '7a+': 7.2, '7b': 7.4, '7b+': 7.5, '7c': 7.7, '7c+': 7.8,
                    '8a': 8.1, '8a+': 8.2, '8b': 8.4, '8b+': 8.5, '8c': 8.7, '8c+': 8.8,
                    '9a': 9.1, '9a+': 9.2, '9b': 9.5, '9b+': 9.6, '9c': 9.9}

    # Convert the grades to numerical values and calculate the mean
    grade_sum = sum([grade_values[grade] for grade in grades])
    mean_grade = grade_sum / len(grades)

    return mean_grade



def calculate_average_score(routes):
    score_dict = {
        "1": 1,
        "2": 2,
        "3": 3,
        "4a": 4.1,
        "4b": 4.2,
        "4c": 4.3,
        "5a": 5.1,
        "5b": 5.2,
        "5c": 5.3,
        "6a": 6.1,
        "6a+": 6.15,
        "6b": 6.2,
        "6b+": 6.25,
        "6c": 6.3,
        "6c+": 6.35,
        "7a": 7.1,
        "7a+": 7.15,
        "7b": 7.2,
        "7b+": 7.25,
        "7c": 7.3,
        "7c+": 7.35,
        "8a": 8.1,
        "8a+": 8.15,
        "8b": 8.2,
        "8b+": 8.25,
        "8c": 8.3,
        "8c+": 8.35,
        "9a": 9.1,
        "9a+": 9.15,
        "9b": 9.2,
        "9b+": 9.25,
        "9c": 9.3,
    }
    score_total = 0
    count = 0
    route_counts = {}
    for route in routes:
        if route in score_dict:
            if route in route_counts:
                route_counts[route] += 1
            else:
                route_counts[route] = 1
            count += 1
    for route, count in route_counts.items():
        score_total += score_dict[route] * count ** 0.5
    if count == 0:
        return 0
    else:
        return round(score_total / count * count ** 0.25, 2)


lru_cache.DEBUG = True


def init():
    logging.info('initializing competition engine...')

    skala_db.init()
    #user_authenticated_fb("c1", "Bob Mob", "bob@mob.com",
    #                       "https://platform-lookaside.fbsbx.com/platform/profilepic/?asid=10224632176365169&height=50&width=50&ext=1648837065&hash=AeTqQus7FdgHfkpseKk")

    #user_authenticated_fb("c1", "Bob Mob2", "bob@mob.com",
    #                       "https://platform-lookaside.fbsbx.com/platform/profilepic/?asid=10224632176365169&height=50&width=50&ext=1648837065&hash=AeTqQus7FdgHfkpseKk")

    #user_authenticated_fb("c2", "Mary J", "mary@j.com",
    #                       "https://platform-lookaside.fbsbx.com/platform/profilepic/?asid=10224632176365169&height=50&width=50&ext=1648837065&hash=AeTqQus7FdgHfkpseKk")

    activities_db.init()

    for competition in skala_db.get_all_competitions().values():
        _migrate_competition(competition)

    logging.info('created ' + COMPETITIONS_DB)

    logging.info("running user migrations - adding gymid to users...")
    emails = get_all_user_emails() # select email from climbers table
    for email in emails:
        user = get_user_by_email(email)
        if user is None:
            logging.info('no climber in db for email: '+str(email))
            continue
        if user.get('gymid') is None:
            if user.get('club') is not None:
                gym = skala_db.get_gym_by_gym_name(user['club'])
                if gym is not None:
                    user['gymid'] = gym['id']
                    logging.info('adding gymid: '+str(gym['id'])+' for user '+str(user['email']))
                    skala_db.upsert_user(user)
                elif user.get('club') in CLUB_TO_GYMID:
                    user['gymid'] = CLUB_TO_GYMID[user.get('club')]
                    skala_db.upsert_user(user)
                else:    
                    logging.info('no gym found for club: '+str(user['club'])+' for user '+str(user['email'])+' confirmed='+str(user.get('is_confirmed')))
        
            #user['gymid'] = ''
    skala_db.update_gym_data(reference_data)
    skala_db.update_users_data()
    skala_db.update_competitions_data()




#internal method.. not locked!!!
def _update_competition(compId, competition):

    if compId is None:
        raise ValueError("cannot update competition with None key");

    competition = _recalculate_waiting_list(competition)
    skala_db._update_competition(compId, competition)
    return competition


def delete_competition(compId):
    if compId is None:
        raise ValueError("cannot delete competition with None key");
    db = lite.connect(COMPETITIONS_DB)

    cursor = db.cursor()

    cursor.execute("delete from " + COMPETITIONS_TABLE + " where id=?  ",
                   [compId])

    db.commit()
    db.close()


def get_competition(compId):
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    count = 0
    one = cursor.execute(
        '''SELECT jsondata FROM ''' + COMPETITIONS_TABLE + ''' where id=? LIMIT 1;''',[compId])
    one = one.fetchone()

    if one is None or one[0] is None:
        return None
    else:
        competition = json.loads(one[0])
        return competition


# this method is for migrating competitions to new format when available
# it is called from init method so on every start of the server
def _migrate_competition(competition):

    needs_updating = False
    status = competition.get('status')
    if isinstance(status, str) and status.isdigit():
        status = int(status)
    if status in legacy_competition_status:
        competition['status'] = legacy_competition_status[status]
        needs_updating = True
    elif status not in STATUS_RULES:
        competition['status'] = competition_status_draft
        needs_updating = True

    # registration_mode 'club' and 'fsgt' used to also say who may register
    if competition.get('registration_mode') in (audience_club, audience_fsgt):
        competition['audience'] = competition['registration_mode']
        competition['registration_mode'] = registration_mode_open
        needs_updating = True

    # competitions created before events were generalized all belong to the FSGT IDF challenge
    for key, default in (('region', 'idf'),
                         ('series_key', FSGT_COMPETITION_AUTREMENT_IDF), ('registration_mode', registration_mode_open)):
        if key not in competition:
            competition[key] = default
            needs_updating = True

    if 'audience' not in competition:
        competition['audience'] = audience_fsgt if competition.get('series_key') == FSGT_COMPETITION_AUTREMENT_IDF else audience_public
        needs_updating = True

    #if competition.get('gym_id') is None:
     #   raise ValueError('gym_id is missing for competition '+str(competition['id']))

    if competition.get('max_participants') is None:
        competition['max_participants'] = 80
        needs_updating = True


    is_ado = 'ado' in competition.get('name','').lower()
   
    if competition.get('competition_type') is None or competition.get('competition_type') not in competition_types.values():
        if is_ado:
            competition['competition_type'] = competition_type_ado
        else:
            competition['competition_type'] = competition_type_adult
        needs_updating = True


    # migrate old calc_type int to slug
    if competition.get('calc_type') is None or competition.get('calc_type') in ['0','1', 0, 1]:
        # if competition is in or after year 2026 apply fsgt2 
        # Determine strategy from year when possible; fallback to legacy mapping

        calc_type = competition['calc_type'] = CalculationStrategy.normalize_strategy_key(str(competition.get('calc_type')))

        if calc_type is None:
            year = None
            date_str = str(competition.get('date') or '')
            if len(date_str) >= 4 and date_str[:4].isdigit():
                year = int(date_str[:4])
            else:
                import re
                m = re.search(r"(\d{4})", date_str)
                if m:
                    year = int(m.group(1))

            if year is not None:
                if year >= 2025:
                    calc_type = 'fsgt1'
                else:
                    calc_type = 'fsgt0'
            else:
                calc_type = 'UNKNOWN'
        competition['calc_type'] = calc_type
        needs_updating = True

    # age_category_type was replaced by calc_type fsgt2 (2026 age categories)
    if 'age_category_type' in competition:
        if competition.get('competition_type') == competition_type_adult and competition['age_category_type'] == 'fsgt2026':
            if competition.get('calc_type') == CalculationStrategyFsgt1.name:
                competition['calc_type'] = CalculationStrategyFsgt2.name
            elif competition.get('calc_type') != CalculationStrategyFsgt2.name:
                logging.warning('competition '+str(competition.get('id'))+' has 2026 age categories but calc_type '+str(competition.get('calc_type'))+'; leaving calc_type unchanged')
        competition.pop('age_category_type')
        for climber in competition['climbers'].values():
            climber.pop('age_category_type', None)
        needs_updating = True


    if competition.get('routesid') is None and competition.get('gym_id') and get_strategy(competition).uses_routes:
        gym = get_gym(competition['gym_id'])
        competition['routesid'] = gym['routesid']


    #if competition.get('routes') is None:
     #   update_competition_details(competition, competition['name'], competition['date'], competition['routesid'], competition.get('instructions'))
    
    # do another check here for routes included in the competition against the routes in the gym
    # do a check that the length of the routesClimbed2 is the same as the length of the routesClimbed

    empty_routes_count = sum(1 for climber in competition['climbers'].values() if not climber.get('routesClimbed2'))
    if empty_routes_count == len(competition['climbers']) and competition.get('routes') is not None:
        competition = setRoutesClimbed2(competition)
        needs_updating = True


    # migrate competition climbers gyms
    for climberid in competition['climbers']:
        climber = competition['climbers'][climberid]
        if climber.get('gymid') is None and climber.get('club') is not None:
            gym = skala_db.get_gym_by_gym_name(climber['club'])
            if gym is not None:
                climber['gymid'] = gym['id']
                needs_updating = True
            else:
                if climber.get('club') in CLUB_TO_GYMID:
                    climber['gymid'] = CLUB_TO_GYMID[climber.get('club')]
                    needs_updating = True
                else:
                    logging.info('Competition climber migration: no gym found for club: '+str(climber['club'])+' for climber id '+str(climberid))

    if needs_updating:
        update_competition(competition['id'], competition)

    return competition




def get_all_competitions():
    return skala_db.get_all_competitions()

def get_all_competitions_using_routes(routesid):
    competitions = skala_db.get_all_competitions()

    competitions2 = []
    for competition in competitions.values():
        if competition.get('routesid') == routesid:
            logging.info('found competition '+str(competition.get('id'))+' using routes '+str(routesid))
            competitions2.append(competition)
    return competitions2


def get_all_gyms_using_routes(routesid):
    gyms = skala_db.get_all_gyms()

    gyms2 = []
    for gym in gyms.values():
        if gym.get('routesid') == routesid:
            logging.info('found gym '+str(gym.get('name'))+' using routes '+str(routesid))
            gyms2.append(gym)
    return gyms2




def get_competitions_by_year(year):
    """
    This function returns the list of events for a season (e.g. 2023-2024).

    Args:
        year (int): The first year of the season (e.g. 2023)
        

    Returns:
        The list of competitions
    """
    if not str(year).isdigit():
        year = datetime.now().year

    # The sport season starts in September and ends in August.
    return skala_db.get_competitions_filtered(date_from=f'{int(year)}-09-01', date_to=f'{int(year)+1}-08-31')


def get_active_competitions():
    competitions = skala_db.get_all_competitions()
    #for key, competition in competitions.items:
     #   if competition.get('status')  in [competition_status_archived]:
      #       competitions.

    active_competitions = {key: competition for key,
                competition in competitions.items() if competition.get('status')  in [competition_status_archived]}

    return active_competitions


def get_user(id):
    return skala_db.get_user(id)


def get_user_by_email(email):
    return skala_db.get_user_by_email(email)


def get_all_user_emails():
    return skala_db.get_all_user_emails()


def get_all_competition_ids():
    return skala_db.get_all_competition_ids()


def get_user_emails_with_competition_id(competition_id):
    users = skala_db.get_users_with_competition_id(competition_id)
    emails = []
    for user in users:
        if user.get('email') is not None:
            emails.append(user.get('email'))
    return emails


                                    
def user_self_update(climber, name, firstname, lastname, nick, sex, club, gymid, dob):
    if climber is None:
        raise ValueError("Climber cannot be None")
 
    try:
        sql_lock.acquire()
        fullname = name or " ".join(part for part in (firstname, lastname) if part)
        newclimber = {
            'fullname': fullname,
            'name': fullname,
            'nick': nick,
            'firstname': firstname,
            'lastname': lastname,
            'sex': sex,
            'club': club,
            'gymid': gymid,
            'dob': dob,
        }
        
        if club is not None:
            gym = skala_db._get_gym(gymid)
            if gym is not None:
                newclimber['gymid'] = gym.get('id')
            else:
                newclimber['gymid'] = ''

        email = climber.get('email')
        if not email:
            raise ValueError("Climber email is required")
        email = email.lower()

        if isinstance(climber, User):
            climber.update(newclimber)
            skala_db._update_user(climber.id, email, climber.to_storage_dict())
        else:
            climber.update(newclimber)
            skala_db._update_user(climber['id'], email, climber)
        logging.info('updated user id ' + str(email))
        
    finally:
        sql_lock.release()
        logging.info("done with user:"+str(email))

    return climber


def upsert_user(user):
    try:
        sql_lock.acquire()
        existing_user = None
        email = user.get('email')
        email = email.lower()
        db = lite.connect(COMPETITIONS_DB)
        cursor = db.cursor()

        if email is not None:
            # prefer the row with this id; several rows can share an email
            existing_user = (skala_db.get_user(user['id']) if user.get('id') else None) or get_user_by_email(email)
            if existing_user is None:
                persisted_user = user.to_storage_dict() if isinstance(user, User) else user
                skala_db._add_user(None, email, persisted_user)
                logging.info('added user id ' + str(email))
            else:
                row_id = existing_user.id
                existing_user.update(user)
                persisted_user = existing_user.to_storage_dict() if isinstance(existing_user, User) else existing_user
                skala_db._update_user(row_id, email, persisted_user)
    finally:
        db.commit()
        db.close()
        sql_lock.release()
        logging.info("upsert_user done with user:"+str(email))
        return existing_user


def user_authenticated_fb(fid, name, email, picture):
    try:
        sql_lock.acquire()
        user = get_user_by_email(email)
        email = email.lower()
        _common_user_validation(user)
        db = lite.connect(COMPETITIONS_DB)
        cursor = db.cursor()
        if user is None:
            newuser = {'fid': fid, 'fname': name, 'email': email, 'fpictureurl': picture }
            _common_user_validation(newuser)
            user = skala_db._add_user(None, email, newuser)
            logging.info('added fb user id ' + str(email))
        else:
            u = {'fid': fid, 'fname': name, 'email': email, 'fpictureurl': picture}
            user.update(u)
            persisted_user = user.to_storage_dict() if isinstance(user, User) else user
            persisted_user.update(u)
            user = skala_db._update_user(user['id'], email, persisted_user)
            logging.info('updated user id ' + str(email))
        return user
    finally:
        db.commit()
        db.close()
        sql_lock.release()
        logging.info("done with user:"+str(email))

# entrance on google authentication
def user_authenticated_google(name, email, picture):
    try:
        sql_lock.acquire()
        user = get_user_by_email(email)
        email = email.lower()
        _common_user_validation(user)
        db = lite.connect(COMPETITIONS_DB)
        cursor = db.cursor()
        if user is None:
            newuser = {'gname': name, 'email': email, 'gpictureurl': picture }
            _common_user_validation(newuser)
            user = skala_db._add_user(None, email, newuser)
            logging.info('added google user id ' + str(email))
        else:
            u = {'gname': name, 'email': email, 'gpictureurl': picture}
            user.update(u)
            persisted_user = user.to_storage_dict() if isinstance(user, User) else user
            persisted_user.update(u)
            user = skala_db._update_user(
                user['id'],
                email,
                persisted_user,
            )
            logging.info('updated google user id ' + str(email))
        return user
    finally:
        db.commit()
        db.close()
        sql_lock.release()
        logging.info("done with user:"+str(email))


# this function is used to set or update password  
# it's also called each time a user authenticates using username/password
# this is so that the user is up to date (format, permissions, etc)
def user_authenticated(email, password):
    try:
        sql_lock.acquire()
        user = get_user_by_email(email)
        email = email.lower()
        
        _common_user_validation(user)
        db = lite.connect(COMPETITIONS_DB)
        cursor = db.cursor()
        if user is None:
            newuser = {'email': email, 'password': password, }
            _common_user_validation(newuser)
            user = skala_db._add_user(None, email, newuser)
            logging.info('added google user id ' + str(email))
        else:
            u = {'email': email, 'password': password}
            user.update(u)
            persisted_user = user.to_storage_dict() if isinstance(user, User) else user
            user = skala_db._update_user(user['id'], email, persisted_user)
            logging.info('update normal user ' + str(email))
        return user
    finally:
       
        sql_lock.release()
        

# this function is used to confirm a user and write them to the db
# the only way that this can be called if a user clicked on a confirmation link
# which means that the user has a valid email
# there is additional step required after this to set the password
def confirm_user(email):
    try:
        sql_lock.acquire()
        user = get_user_by_email(email)
        if user is not None and user.get('is_confirmed') == True:
            return user
        
        
        _common_user_validation(user)
        
        if user is None:
            newuser = {'email': email, 'is_confirmed': True}
            _common_user_validation(newuser)
            user = skala_db._add_user(None, email, newuser)
            logging.info('added confirmed user email' + str(email))
        else:
            user['is_confirmed'] = True
            persisted_user = user.to_storage_dict() if isinstance(user, User) else user
            user = skala_db._update_user(user['id'], email, persisted_user)
        
            #logging.info('normal user is confirmed ' + str(email))
        return user
    finally:
        sql_lock.release()




def _common_user_validation(user):
    if user is None:
        return

    permissions = user.get('permissions')
    if permissions is None:
        permissions = get_permissions(user)
        user['permissions'] = permissions

    is_confirmed = user.get('is_confirmed')
    if is_confirmed is None:
        user['is_confirmed'] = False
    if user.get('gpictureurl') is not None or user.get('fpictureurl') is not None:
        user['is_confirmed'] = True

    


# returns base empty permissions dictionary
# who can create new competition? gym admins?
def get_permissions(user):
    permissions = {}
    if user is None or user.get('permissions') is None:
        permissions = User.generate_permissions()
    else:
        permissions = user.get('permissions', User.generate_permissions())

    return permissions






def has_permission_for_competition(competitionId, user):
    permissions = get_permissions(user)
    huh = competitionId in permissions['competitions']
    return competitionId in permissions['competitions'] or User.is_admin(user)


# competition admins and scorers of this competition
def can_update_presence(user, competition):
    if user is None or competition is None:
        return False
    return has_permission_for_competition(competition['id'], user)


def add_user_permission_create_competition(user):
    return skala_db.add_user_permission(user,'create_competition')


def add_user_permission_create_gym(user):
    return skala_db.add_user_permission(user,'create_gym')

def add_user_permission_update_routes(user):
    return skala_db.add_user_permission(user,'update_routes')

def add_user_permission_edit_competition(user):
    return skala_db.add_user_permission(user,'edit_competition')


def has_permission_for_gym(gym_id, user):
    permissions = get_permissions(user)
    #huh = gym_id in permissions['gyms']
    return gym_id in permissions['gyms'] or User.is_admin(user)


# modify permission to edit specific competition to a user
def modify_user_permissions_to_competition(user, competition_id, action="ADD"):
    return skala_db.modify_user_permissions_to_competition(user, competition_id, action)


def remove_user_permissions_to_competition(user, competition_id):
    return skala_db.modify_user_permissions_to_competition(user, competition_id, "REMOVE")


def add_user_permissions_to_gym(user, gym_id):
    return skala_db.modify_user_permissions_to_gym(user, gym_id, "ADD")


def remove_user_permissions_to_gym(user, gym_id):
    return skala_db.modify_user_permissions_to_gym(user, gym_id, "REMOVE")


def can_create_competition(climber):
    if climber is None:
        return False
    permissions = climber.get('permissions')
    if 'create_competition' in permissions['general'] or User.is_admin(climber):
        return True
    return False
    


def can_edit_competition(climber, competition):
    permissions = get_permissions(climber)
    if User.is_admin(climber) \
        or ('edit_competition' in permissions['general'] \
        and competition['id'] in permissions['competitions']):
        return True
    return False


def can_edit_users(user):
    if user is None:
        return False
    return User.is_admin(user)


def competition_can_be_deleted(competition):
    climbers = competition.get('climbers')
    
    if climbers is not None and len(climbers)>0:
        return False
    if competition['status'] != competition_status_draft:
        return False

    return True
    


# can update routes if:
# user has update_routes general permission
# competition is in scoring or inprogress status
# user has permission for the given competition
def has_permission_update_routes(user):
    if user is None: 
        return False
    
    permissions = user.get('permissions')

    if 'update_routes' in permissions.get('general', []):
        return True

    return False

# can update routes if:
# user has update_routes general permission
# competition is in scoring or inprogress status
# user has permission for the given competition
def can_update_routes(user, competition):
    if user is None or competition is None: 
        return False
    
    permissions = user.get('permissions')

    if competition is None:
        if 'update_routes' in permissions.get('general', []):
            return True
        else:
            return False

    if ('update_routes' in permissions['general'] or 'edit_competition' in permissions['general']) \
            and status_allows(competition, 'enter_routes')\
            and competition['id'] in permissions['competitions']:
        return True

    return False


# checks if user can register for a competition
def can_register(user, competition):
    if competition is None:
        raise ValueError('competition cannot be None')

    if user is not None:
        climbers = competition['climbers']
        for cid in climbers:
            if climbers[cid]['id']==user['id']:
                return 'error5321'

    if len(competition['climbers']) >= 200:
        return 'error5323'

    # competition is in the correct state then allow
    if competition_accepts_registrations(competition):
        return ""
    else:
        return 'error5322'


def competition_accepts_registrations(competition):
    return status_allows(competition, 'register') and _takes_registrations(competition)


# checks if user can register for a competition
def is_registered(user, competition):
    if competition is None:
        raise ValueError('competition cannot be None')

    if user is not None:
        climbers = competition['climbers']
        for cid in climbers:
            if climbers.get(cid).get('id')==user['id']:
                return True

    return False


# checks if user can unregister from a competition
def can_unregister(user, competition):
    if competition is None:
        raise ValueError('competition cannot be None')

    if not status_allows(competition, 'register'):
        return False
    
    if user is not None:
        climbers = competition['climbers']
        for cid in climbers :
            if climbers.get(cid).get('id').lower()==user['id'].lower():
                return True

    return False


# allow to edit routes in a gym
def can_edit_gym(user, gym):
    if user is None or gym is None: 
        return False
    permissions = user.get('permissions')
    if gym['id'] in permissions['gyms'] or User.is_admin(user):
        return True
    return False


# TODO break out the count test here and do how it's done for competition count
# the problem is that there is a call from skala_api to check if user has 
def can_create_gym(user):
    permissions = user.get('permissions')
    if 'create_gym' in permissions['general'] or User.is_admin(user):
        return True
    if len(skala_db.search_gym_by_owner(user['id'])) == 0:
        return True
    return False


# this overwrites details from competition registration to the main user entry
# these details will be used for next competition registration
# these details are deemed the most recent and correct
def user_registered_for_competition(climberId, name, firstname, lastname, email, sex, club, gymid, dob):
    skala_db.user_registered_for_competition(climberId, name, firstname, lastname, email, sex, club, gymid, dob)


def update_gym_routes(gymid, routesid, jsondata):
    skala_db._update_gym_routes(gymid, routesid, jsondata)


def update_gym(gymid, jsondata):
    skala_db._update_gym(gymid, jsondata)


def update_routes(routesid, jsondata):
    skala_db._update_routes(routesid, jsondata)


def get_gym(gymid):
    gym = None
    try:
        sql_lock.acquire()
        gym = skala_db._get_gym(gymid)
    finally:
        sql_lock.release()
        #logging.info("retrieved gym by id  "+str(gymid))
        return gym


def get_gyms(status=None):
    gyms = None
    try:
        sql_lock.acquire()
        gyms = skala_db._get_gyms(status)
    except Exception as e:
        logging.error('error getting gyms: '+str(e))
    finally:
        sql_lock.release()
        logging.info("retrieved all gyms  ")
        return gyms


def get_gyms_by_ids(ids):
    gyms = None
    try:
        sql_lock.acquire()
        gyms = skala_db._get_gyms_by_ids(ids)
    finally:
        sql_lock.release()
        logging.info("retrieved gyms by ids: " + str(ids))
    return gyms


def get_gym_by_owner(user_id):
    gym = None
    try:
        sql_lock.acquire()
        gym = skala_db.get_gym_by_owner(user_id)
    finally:
        sql_lock.release()
        logging.info("retrieved gym by owner id  "+str(user_id))
        return gym
    

def get_routes(routesid):
    if routesid is None:
        # generate routes
        #return generate_dummy_routes(100)
        raise ValueError('routesid cannot be None')
    else:
        routes = skala_db._get_routes(routesid)
        if routes is None:
            return None

        if type(routes) == list:
            routesdict = {"id":routesid, "routes":routes}
            skala_db._update_routes(routesid, routesdict)
            routes = routesdict
        
        return routes


def get_route(routesid, route_id):
    routes = get_routes(routesid)
    if routes is None:
        return None
    routes = routes['routes']
    for route in routes:
        if route['id'] == route_id:
            return route
    return None


def get_routes_by_gym_id(gym_id):
    return skala_db.get_routes_by_gym_id(gym_id)


def get_all_routes_ids():
    return skala_db.get_all_routes_ids()


def add_gym(user, gymid, routesid, name, logo_img_id=None, homepage=None, address=None, organization=None, routesA=None):
    if gymid is None:
        gymid = str(uuid.uuid4().hex)

    # Build Gym via domain object and set initial status
    gym_obj = Gym(
        gymid=gymid,
        routesid=routesid,
        name=name,
        added_by=user['id'],
        logo_img_id=logo_img_id,
        homepage=homepage,
        address=address,
        organization=organization,
        routesA=routesA,
    )
    gym_obj.update_gym_status(reference_data.get('gym_status').get('created'))
    gymjson = gym_obj.get_gym_json()
    skala_db._add_gym(gymid, routesid, gymjson)

    gym_permissions = user['permissions']['gyms']
    gym_permissions.append(gymid)
    skala_db.upsert_user(user)

    return gymjson


def delete_gym(gym_id):
    if gym_id is None:
        return
    try:
        sql_lock.acquire()
        skala_db._delete_gym(gym_id)
        skala_db._delete_routes_by_gymid(gym_id)
    finally:
        sql_lock.release()
        logging.info("deleted gym and routes for "+gym_id)


# this is used from batch edit

def delete_routes(routes_id):
    if routes_id is None:
        return   
    gym = skala_db.get_gym_by_routes_id(routes_id)
    if gym is None:
        raise ValueError('Cannot find gym for routes id: '+str(routes_id))
           
    if gym.get('routesid') == routes_id:
        raise ValueError('Cannot delete routes that are assigned the default routes to a gym: '+str(gym['name']))
        
    try:
        sql_lock.acquire()
        c1 = get_all_competitions_using_routes(routes_id)
        c2 = get_all_gyms_using_routes(routes_id)
        if len(c1) == 0 and len(c2) == 0:
            try:
                logging.info('deleting routes' + routes_id)
                
                skala_db.delete_routes(routes_id)
                jsonobject = {"status": "success", "label": "routes_deleted"}
            except Exception as e:
                logging.error(f'Error deleting routes {id}: {str(e)}')
                jsonobject = {"status": "error", "label": "exception_deleting_routes", "message": str(e)}
        else:
            # Extract id and name for competitions
            competitions = [{'id': comp['id'], 'name': comp['name']} for comp in c1]
            
            # Extract id and name for gyms
            gyms = [{'id': gym['id'], 'name': gym['name']} for gym in c2]
            
            jsonobject = {
                "status": "error",
                "label": "cannot_delete_routes",
                "competitions": competitions,
                "gyms": gyms
            }

        
    finally:
        sql_lock.release()
        logging.info("deleted routes for "+routes_id)
        return jsonobject



#routesid is the default routes to display
#routes array has ids of all routes belonging to this gym
def get_gym_json(gymid, routesid, name, added_by, logo_img_id, homepage, address, organization, routesA):
    """Create a gym JSON using the `Gym` domain class for consistency."""
    gym = Gym(
        gymid=gymid,
        routesid=routesid,
        name=name,
        added_by=added_by,
        logo_img_id=logo_img_id,
        homepage=homepage,
        address=address,
        organization=organization,
        routesA=routesA,
    )
    return gym.get_gym_json()


def update_gym_coordinates(gymJson, lat, lon):
    # ensure that lat and lon are valid numbers
    if lat is None or lon is None:
        return gymJson
    
    # test lat and lon to be valid numbers 
    try:
        lat = float(lat)
        lon = float(lon)
    except ValueError:
        logging.info('lat or lon are not valid numbers lat='+str(lat)+' lon='+str(lon))
        return gymJson

    gymJson['lat'] = lat
    gymJson['lon'] = lon
    return gymJson


# replaces or adds routes depending if routesid is found
def upsert_routes(routesid, gym_id, routes):
    try:
        if routesid is None or routes is None:
            return None
        sql_lock.acquire()
        existing_routes = get_routes(routesid)
        
        logging.info("aa routes are a "+ str(type(routes)))

        if existing_routes is None:
            skala_db._add_routes(routesid, gym_id, routes)
            logging.info('routes added ' + str(routesid))
        else:
            skala_db._update_routes(routesid, routes)
            logging.info('routes updated ' + str(routesid))
    finally:
        sql_lock.release()
        logging.info("done with routes :"+str(routesid))
        return routes


def send_email_to_participants(competition, sent_by, email_content):
    recipientCount=0
    if email_content is not None and len(email_content) > 10:
        #print("email_content: " + email_content)
        for climber_id in competition['climbers']:
            email_to = competition['climbers'][climber_id]['email']
            #print("sending email to: " + email_to)
            competition_url = url_for('app_ui.getCompetition', competitionId=competition['id'], _external=True)
            email_sender.send_email_to_participant(competition['name'],competition_url, email_to, email_content)
            recipientCount += 1
        users = skala_db.get_users_by_gym_id(competition['gym_id']) if competition.get('gym_id') else []
        for user in users:
            if user.get('permissions') is None or user.get('permissions').get('competitions') is None:
                continue 
            if competition['id'] in user['permissions']['competitions']:
                email_to = user['email']
                competition_url = url_for('app_ui.getCompetition', competitionId=competition['id'], _external=True)
                email_sender.send_email_to_participant(competition['name'],competition_url, email_to, email_content)
                recipientCount += 1
        emails = competition.get('emails')
        if emails is None:
            emails = []
        email_content = base64.b64encode(email_content.encode('utf-8')).decode('utf-8')
        time_sent = (datetime.now()).strftime('%Y-%m-%d %H:%M:%S')
        email = {'content': email_content, 'recipientCount': recipientCount, 'date': time_sent, 'sent_by': sent_by}
        emails.append(email)
        competition['emails'] = emails
        update_competition(competition['id'], competition)
    return recipientCount


def add_testing_data():
    create_competition("abc", "FSGT 2021/2022", "20220101", "ESC 15")
    create_competition("def", "FSGT 2021/2022", "20220207", "Tremblay")
    create_competition("ghi", "FSGT 2021/2022", "20220312", "Roc 14")

    addClimber("c1", "abc", "c1@a.com", "Bob Mob", "Nanterre", "M")
    addClimber("c2", "abc", "c2@a.com", "Mary J", "Ville", "F")
    addClimber("c3", "abc", "c3@a.com", "Jean Li", "ESC15", "F")
    addClimber("c4", "abc", "c4@a.com", "Rose Rose", "Ville", "F")

    addClimber("c5", "abc", "c5@a.com", "Rudolf", "Nanterre", "M", 1)
    addClimber("c6", "abc", "c6@a.com", "Gary", "Ville", "m", 1)
    addClimber("c7", "abc", "c7@a.com", "Philomena", "ESC15", "F", 1)
    addClimber("c8", "abc", "c8@a.com", "Beatrice", "Ville", "F", 1)

    addClimber("c9", "abc", "c9@a.com", "Gianni", "Nanterre", "M", 2)
    addClimber("c10", "abc", "c10@a.com", "Monty", "Ville", "m", 2)
    addClimber("c11", "abc", "c11@a.com", "Rijka", "ESC15", "F", 2)
    addClimber("c12", "abc", "c12@a.com", "Salomona", "Ville", "F", 2)

    addClimber("c13", "abc", "c13@a.com", "Donny", "Nanterre", "M", 0)
    addClimber("c14", "abc", "c14@a.com", "Mark", "Ville", "m", 0)
    addClimber("c15", "abc", "c15@a.com", "Sonia", "ESC15", "F", 0)
    addClimber("c16", "abc", "c16@a.com", "Wilma", "Ville", "F", 0)

    setRoutesClimbed("abc", "c1", [2, 3, 4, 5, 7, 12, 17, 19, 24, 21, 24, 25, 26])
    addRouteClimbed("abc", "c1", 13)
    addRouteClimbed("abc", "c1", 14)
    addRouteClimbed("abc", "c1", 15)
    addRouteClimbed("abc", "c1", 16)

    setRoutesClimbed("abc", "c2", [2, 3, 4, 12, 13, 17, 24, 21, 24, 25, 26])
    setRoutesClimbed("abc", "c3", [1, 5, 6, 12, 13, 17,24, 25, 13, 15, 24])
    setRoutesClimbed("abc", "c4", [1, 13, 17, 24, 26, 52, 25, 34, 3, 4, 24])
    setRoutesClimbed("abc", "c5", [1, 13, 17, 14, 15, 16, 24, 25])
    setRoutesClimbed("abc", "c6", [1, 2, 3, 5, 7, 13, 14, 15, 15, 24, 25])
    setRoutesClimbed("abc", "c7", [1, 13, 14, 15, 16, 24, 25])
    setRoutesClimbed("abc", "c8", [2, 3, 12, 13, 14, 24, 25])

    setRoutesClimbed("abc", "c9", [2, 3, 12, 14, 24])
    setRoutesClimbed("abc", "c10", [2, 3, 4, 12, 13, 17, 18])
    setRoutesClimbed("abc", "c11", [2, 3, 4, 5, 12, 14, 24])
    setRoutesClimbed("abc", "c12", [2, 3, 4, 6, 4, 12])

    setRoutesClimbed("abc", "c13", [2, 3, 7, 8, 12, 15, 24])
    setRoutesClimbed("abc", "c14", [2, 3, 6, 7, 8, 12, 15, 17])
    setRoutesClimbed("abc", "c15", [2, 3, 4, 8, 12, 16, 17, 24])
    setRoutesClimbed("abc", "c16", [2, 3, 5, 12, 16, 17, 24])

    # competition def
    addClimber("c1", "def", "c1@a.com", "Bob Mob", "ESC15", "M")
    addClimber("c2", "def", "c2@a.com", "Ryan Pal", "Ville", "M")

    addClimber("c3", "def", "c3@a.com", "Jean Li", "ESC15", "F")
    addClimber("c4", "def", "c4@a.com", "Rose Rose", "Ville", "F")

    addClimber("c5", "def", "c5@a.com", "Rudolf", "Nanterre", "M", 1)
    addClimber("c6", "def", "c6@a.com", "Gary", "Ville", "m", 1)
    addClimber("c7", "def", "c7@a.com", "Philomena", "ESC15", "F", 1)
    addClimber("c8", "def", "c8@a.com", "Beatrice", "Ville", "F", 1)

    setRoutesClimbed("def", "c1", [1, 12, 24])
    setRoutesClimbed("def", "c2", [1, 12, 25])

    setRoutesClimbed("def", "c3", [1, 12, 24])
    setRoutesClimbed("def", "c4", [1 ,12, 25])

    setRoutesClimbed("def", "c5", [1, 12, 24])
    setRoutesClimbed("def", "c6", [1, 12, 25])

    setRoutesClimbed("def", "c7", [1, 12, 24])
    setRoutesClimbed("def", "c8", [1 ,12, 25])

    recalculate("abc")


def load_csv_routes():
    with open('topo-nanterre.csv', newline='') as csvfile:
        reader = csv.DictReader(csvfile)
        routes = {'routes':[]}
        for row in reader:
             routes.get('routes').append(row)
    return routes




def get_img(img_id):
    return skala_db.get_image(img_id)


def load_test_routeset_dict():
    return {'routes': [
        {'id': '111', 'routenum': '1', 'line': '1', 'colorfr': 'Vert', 'color1': '#2E8B57', 'color2': '', 'grade': '4b', 'name': 'Dummy route', 'openedby': '', 'opendate': '', 'notes': 'dummy routes'},
        {'id': '222', 'routenum': '2', 'line': '1', 'colorfr': 'Rouge', 'color1': '#FF0000', 'color2': '', 'grade': '5a+', 'name': "L'égyptienne", 'openedby': 'Sebastiao', 'opendate': 'dec.-21', 'notes': 'Départ bas / horizontal'},
        {'id': '333', 'routenum': '3', 'line': '1', 'colorfr': 'Gris', 'color1': '#708090', 'color2': '', 'grade': '5b+', 'name': 'Fifty shades of grès', 'openedby': 'Olivier', 'opendate': 'oct.-19', 'notes': 'sans arête'},
        {'id': '444', 'routenum': '4', 'line': '1', 'colorfr': 'Marron', 'color1': '#A0522D', 'color2': '', 'grade': '5c', 'name': 'James Brown', 'openedby': 'Florian, Guillaume, Paulo', 'opendate': 'oct.-19', 'notes': ''},
        {'id': '', 'routenum': '5', 'line': '1', 'colorfr': 'Rose marbré', 'color1': '#FF69B4', 'color2': '', 'grade': '6b', 'name': 'Jeny dans le 6', 'openedby': 'Guillaume', 'opendate': 'dec.-21', 'notes': ''},
        {'id': '', 'routenum': '6', 'line': '1', 'colorfr': 'Jaune', 'color1': '#FFFF00', 'color2': '', 'grade': '6a+', 'name': '', 'openedby': '', 'opendate': 'déc.-17', 'notes': ''},
        {'id': '', 'routenum': '7', 'line': '2', 'colorfr': 'Orange', 'color1': '#FFA500', 'color2': '', 'grade': '5a', 'name': "Jeanne d'Arc", 'openedby': 'Jeanne', 'opendate': 'avr.-19', 'notes': 'voie enfants'},
        {'id': '', 'routenum': '8', 'line': '2', 'colorfr': 'Rose', 'color1': '#FF69B4', 'color2': '', 'grade': '5a+', 'name': 'Spacy', 'openedby': 'Sebastiao', 'opendate': 'avr.-19', 'notes': ''},
        {'id': '', 'routenum': '9', 'line': '2', 'colorfr': 'Mauve', 'color1': '#800080', 'color2': '', 'grade': '5b', 'name': "L'araignée mauve", 'openedby': 'Pol', 'opendate': 'nov.-19', 'notes': ''},
        {'id': '', 'routenum': '10', 'line': '2', 'colorfr': 'Blanc', 'color1': '#FFFFFF', 'color2': '', 'grade': '6b', 'name': '', 'openedby': 'Franck', 'opendate': 'fev-22', 'notes': ''},
        {'id': '', 'routenum': '11', 'line': '2', 'colorfr': 'Bleu', 'color1': '#0000FF', 'color2': '', 'grade': '5c', 'name': 'Hématome', 'openedby': 'Aurélien, Guillaume', 'opendate': 'fev-22', 'notes': ''},
        {'id': '', 'routenum': '12', 'line': '2', 'colorfr': 'Gris', 'color1': '#708090', 'color2': '', 'grade': '5c', 'name': '', 'openedby': 'Nicolas', 'opendate': 'dec.-21', 'notes': ''},
        {'id': '', 'routenum': '13', 'line': '3', 'colorfr': 'Rose marbré', 'color1': '#FF69B4', 'color2': '', 'grade': '4b', 'name': '', 'openedby': '', 'opendate': 'avr.-17', 'notes': ''},
        {'id': '', 'routenum': '14', 'line': '3', 'colorfr': 'Orange', 'color1': '#FFA500', 'color2': '', 'grade': '5a+', 'name': '', 'openedby': 'Sandrine, Sébastien', 'opendate': 'oct.-18', 'notes': ''},
        {'id': '', 'routenum': '15', 'line': '3', 'colorfr': 'Jaune', 'color1': '#FFFF00', 'color2': '', 'grade': '5c', 'name': 'Jaune Lennon', 'openedby': 'Olivier', 'opendate': 'oct.-19', 'notes': ''},
        {'id': '', 'routenum': '16', 'line': '3', 'colorfr': 'Vert', 'color1': '#2E8B57', 'color2': '', 'grade': '6a', 'name': '', 'openedby': 'Hélène', 'opendate': 'dec.-21', 'notes': ''},
        {'id': '', 'routenum': '17', 'line': '4', 'colorfr': 'Noir', 'color1': '#000000', 'color2': '', 'grade': '4a', 'name': '', 'openedby': '', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '18', 'line': '4', 'colorfr': 'Bleu', 'color1': '', 'color2': '', 'grade': '5b', 'name': 'Mousse bleue', 'openedby': 'Sebastiao', 'opendate': 'dec.-21', 'notes': ''},
        {'id': '', 'routenum': '19', 'line': '4', 'colorfr': 'Blanc', 'color1': '', 'color2': '', 'grade': '6a', 'name': '', 'openedby': 'Franck', 'opendate': 'fev-22', 'notes': ''},
        {'id': '', 'routenum': '20', 'line': '4', 'colorfr': 'Rouge', 'color1': '', 'color2': '', 'grade': '5c', 'name': '', 'openedby': '', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '21', 'line': '4', 'colorfr': 'Orange', 'color1': '#FFA500', 'color2': '', 'grade': '6a', 'name': '', 'openedby': '', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '22', 'line': '5', 'colorfr': 'Orange', 'color1': '#FFA500', 'color2': '', 'grade': '6 ?', 'name': '', 'openedby': 'Jérôme', 'opendate': 'dec.-21', 'notes': ''},
        {'id': '', 'routenum': '23', 'line': '5', 'colorfr': 'Noir marbré', 'color1': '', 'color2': '', 'grade': '4c', 'name': 'Marble bubble', 'openedby': 'Sebastiao', 'opendate': 'oct.-19', 'notes': ''},
        {'id': '', 'routenum': '24', 'line': '5', 'colorfr': 'Jaune', 'color1': '#FFFF00', 'color2': '', 'grade': '5a', 'name': 'Et toc', 'openedby': 'Jérôme', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '25', 'line': '5', 'colorfr': 'Bleu', 'color1': '', 'color2': '', 'grade': '5c', 'name': 'La bleusaille', 'openedby': 'Sebastiao', 'opendate': 'dec.-21', 'notes': ''},
        {'id': '', 'routenum': '26', 'line': '5', 'colorfr': 'Vert', 'color1': '#2E8B57', 'color2': '', 'grade': '5c', 'name': "C'est vert", 'openedby': 'Olivier', 'opendate': 'fev-22', 'notes': ''},
        {'id': '', 'routenum': '27', 'line': '5', 'colorfr': 'Gris', 'color1': '#708090', 'color2': '', 'grade': '5c+', 'name': 'La base', 'openedby': 'Jérôme', 'opendate': 'avr.-17', 'notes': ''},
        {'id': '', 'routenum': '28', 'line': '5', 'colorfr': 'Rose', 'color1': '#FF69B4', 'color2': '', 'grade': '5c', 'name': 'Pollux', 'openedby': 'Ivan', 'opendate': 'nov.-19', 'notes': 'sans arête'},
        {'id': '', 'routenum': '29', 'line': '5', 'colorfr': 'Orange', 'color1': '', 'color2': '', 'grade': '6a', 'name': 'Peace mémé', 'openedby': 'Jérôme', 'opendate': '', 'notes': 'sans arête'},
        {'id': '', 'routenum': '30', 'line': '5', 'colorfr': 'Vert marbré', 'color1': '#2E8B57', 'color2': '', 'grade': '6a+/6b ?', 'name': '', 'openedby': 'Estelle', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '31', 'line': '6', 'colorfr': 'Rose marbré', 'color1': '#FF69B4', 'color2': '', 'grade': '6b', 'name': '', 'openedby': '', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '32', 'line': '7', 'colorfr': 'Jaune', 'color1': '#FFFF00', 'color2': '', 'grade': '4c', 'name': 'Début de séance', 'openedby': 'Rémy', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '33', 'line': '7', 'colorfr': 'Bleu marbré', 'color1': '', 'color2': '', 'grade': '5b', 'name': '', 'openedby': '', 'opendate': 'juil.-18', 'notes': ''},
        {'id': '', 'routenum': '34', 'line': '7', 'colorfr': 'Vert', 'color1': '#2E8B57', 'color2': '', 'grade': '5c+', 'name': 'La coulée verte', 'openedby': 'Sebastien, Yohan', 'opendate': 'dec.-21', 'notes': ''},
        {'id': '', 'routenum': '35', 'line': '8', 'colorfr': 'Rouge marbré', 'color1': '', 'color2': '', 'grade': '6a', 'name': 'Timal', 'openedby': 'Jérôme', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '36', 'line': '8', 'colorfr': 'Orange', 'color1': '', 'color2': '', 'grade': '6c+', 'name': '', 'openedby': '', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '37', 'line': '8', 'colorfr': 'Rose marbré', 'color1': '', 'color2': '', 'grade': '7b', 'name': '', 'openedby': '', 'opendate': '', 'notes': 'suite de la voie en 6'},
        {'id': '', 'routenum': '38', 'line': '9', 'colorfr': 'Noir', 'color1': '', 'color2': '', 'grade': '5a+', 'name': '', 'openedby': '', 'opendate': 'oct.-18', 'notes': ''},
        {'id': '', 'routenum': '39', 'line': '9', 'colorfr': 'Bleu', 'color1': '', 'color2': '', 'grade': '5c', 'name': '', 'openedby': '', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '40', 'line': '9', 'colorfr': 'Gris', 'color1': '#708090', 'color2': '', 'grade': '6a+', 'name': 'Cour-âge', 'openedby': 'Jérôme', 'opendate': 'avr.-19', 'notes': 'dièdre'},
        {'id': '', 'routenum': '41', 'line': '9', 'colorfr': 'Rouge', 'color1': '', 'color2': '', 'grade': '6b', 'name': '', 'openedby': '', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '42', 'line': '9', 'colorfr': 'Blanc', 'color1': '', 'color2': '', 'grade': '6c/7a ?', 'name': '', 'openedby': 'Franck', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '43', 'line': '10', 'colorfr': 'Violet', 'color1': '', 'color2': '', 'grade': '5a', 'name': '', 'openedby': '', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '44', 'line': '10', 'colorfr': 'Jaune', 'color1': '#FFFF00', 'color2': '', 'grade': '5b+', 'name': '', 'openedby': 'Jennifer', 'opendate': 'dec.-21', 'notes': ''},
        {'id': '', 'routenum': '45', 'line': '10', 'colorfr': 'Vert', 'color1': '', 'color2': '', 'grade': '6a ?', 'name': '', 'openedby': 'Franck', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '46', 'line': '11', 'colorfr': 'Rouge', 'color1': '', 'color2': '', 'grade': '6c', 'name': "Au nom de l'amour", 'openedby': 'Jérôme', 'opendate': 'oct.-19', 'notes': ''},
        {'id': '', 'routenum': '47', 'line': '11', 'colorfr': 'Noir marbré', 'color1': '', 'color2': '', 'grade': '7b', 'name': '', 'openedby': '', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '48', 'line': '12', 'colorfr': 'Rose marbré', 'color1': '', 'color2': '', 'grade': '5c', 'name': '', 'openedby': 'Jérôme', 'opendate': 'dec.-21', 'notes': ''},
        {'id': '', 'routenum': '49', 'line': '12', 'colorfr': 'Orange', 'color1': '#FFA500', 'color2': '', 'grade': '6a', 'name': 'Pozer', 'openedby': 'Jérôme', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '50', 'line': '12', 'colorfr': 'Mauve', 'color1': '', 'color2': '', 'grade': '6c', 'name': 'Carma-sutra', 'openedby': 'Jérôme', 'opendate': 'fév-19', 'notes': ''},
        {'id': '', 'routenum': '51', 'line': '12', 'colorfr': 'Jaune', 'color1': '#FFFF00', 'color2': '', 'grade': '6c+', 'name': '', 'openedby': '', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '52', 'line': '12', 'colorfr': 'Bleu', 'color1': '', 'color2': '', 'grade': '7b', 'name': 'Serrerbrale', 'openedby': 'Jérôme', 'opendate': 'nov.-19', 'notes': ''},
        {'id': '', 'routenum': '53', 'line': '12', 'colorfr': 'Vert', 'color1': '#2E8B57', 'color2': '', 'grade': '7b', 'name': '', 'openedby': '', 'opendate': 'déc.-17', 'notes': ''},
        {'id': '', 'routenum': '54', 'line': '12', 'colorfr': 'Blanc', 'color1': '', 'color2': '', 'grade': '8a ?', 'name': '', 'openedby': 'Jérôme', 'opendate': 'dec.-21', 'notes': ''},
        {'id': '', 'routenum': '55', 'line': '13', 'colorfr': 'Noir', 'color1': '', 'color2': '', 'grade': '5b', 'name': '', 'openedby': '', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '56', 'line': '13', 'colorfr': 'Bleu', 'color1': '', 'color2': '', 'grade': '6c', 'name': '', 'openedby': 'Franck', 'opendate': 'fev-22', 'notes': ''},
        {'id': '', 'routenum': '57', 'line': '13', 'colorfr': 'Rouge', 'color1': '', 'color2': '', 'grade': '6c', 'name': '', 'openedby': 'Jérôme', 'opendate': 'dec.-21', 'notes': ''},
        {'id': '', 'routenum': '58', 'line': '13', 'colorfr': 'Rose', 'color1': '', 'color2': '', 'grade': '6c', 'name': '', 'openedby': '', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '59', 'line': '14', 'colorfr': 'Orange', 'color1': '#FFA500', 'color2': '', 'grade': '5a', 'name': '', 'openedby': '', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '60', 'line': '14', 'colorfr': 'Marron', 'color1': '', 'color2': '', 'grade': '6a', 'name': '', 'openedby': '', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '61', 'line': '14', 'colorfr': 'Vert marbré', 'color1': '#2E8B57', 'color2': '', 'grade': '6b+', 'name': '', 'openedby': 'Franck', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '62', 'line': '15', 'colorfr': 'Rouge', 'color1': '', 'color2': '', 'grade': '6a', 'name': 'Doigt döner', 'openedby': 'Olivier, Rémy', 'opendate': 'avr.-19', 'notes': ''},
        {'id': '', 'routenum': '63', 'line': '15', 'colorfr': 'Rose marbré', 'color1': '', 'color2': '', 'grade': '6a', 'name': '', 'openedby': 'Franck', 'opendate': 'fev-22', 'notes': ''},
        {'id': '', 'routenum': '64', 'line': '15', 'colorfr': 'Jaune', 'color1': '#FFFF00', 'color2': '', 'grade': '6a+', 'name': 'Rire jaune', 'openedby': 'Aurélien, Guillaume', 'opendate': 'dec.-21', 'notes': ''},
        {'id': '', 'routenum': '65', 'line': '15', 'colorfr': 'Noir marbré', 'color1': '', 'color2': '', 'grade': '7a ?', 'name': '', 'openedby': 'Jérôme', 'opendate': 'fev-22', 'notes': ''},
        {'id': '', 'routenum': '66', 'line': '15', 'colorfr': 'Vert', 'color1': '#2E8B57', 'color2': '', 'grade': '6c', 'name': '', 'openedby': 'Franck', 'opendate': 'déc.-17', 'notes': ''},
        {'id': '', 'routenum': '67', 'line': '15', 'colorfr': 'Blanc', 'color1': '', 'color2': '', 'grade': '7a+', 'name': '', 'openedby': 'Franck', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '68', 'line': '16', 'colorfr': 'Orange', 'color1': '', 'color2': '', 'grade': '5b', 'name': '', 'openedby': 'Franck', 'opendate': 'oct.-18', 'notes': ''},
        {'id': '', 'routenum': '69', 'line': '16', 'colorfr': 'Rose', 'color1': '', 'color2': '', 'grade': '5c+', 'name': '', 'openedby': 'Franck', 'opendate': 'fev-22', 'notes': ''},
        {'id': '', 'routenum': '70', 'line': '16', 'colorfr': 'Rouge', 'color1': '', 'color2': '', 'grade': '6a', 'name': '', 'openedby': 'Franck', 'opendate': 'fev-22', 'notes': 'départ commun 5c en 17'},
        {'id': '', 'routenum': '71', 'line': '16', 'colorfr': 'Bleu marbré', 'color1': '', 'color2': '', 'grade': '6b', 'name': '', 'openedby': 'Franck', 'opendate': 'oct.-18', 'notes': ''},
        {'id': '', 'routenum': '72', 'line': '16', 'colorfr': 'Gris', 'color1': '', 'color2': '', 'grade': '6b', 'name': 'Pince-mi pince-la', 'openedby': 'Jérôme', 'opendate': 'dec.-21', 'notes': 'colonnettes'},
        {'id': '', 'routenum': '73', 'line': '17', 'colorfr': 'Rouge', 'color1': '', 'color2': '', 'grade': '5c', 'name': '', 'openedby': 'Franck', 'opendate': 'fev-22', 'notes': 'départ commun 6a en 16'},
        {'id': '', 'routenum': '74', 'line': '17', 'colorfr': 'Vert', 'color1': '#2E8B57', 'color2': '', 'grade': '5a', 'name': 'Joker', 'openedby': 'Eftalya, Sebastiao', 'opendate': 'nov.-19', 'notes': ''},
        {'id': '', 'routenum': '75', 'line': '17', 'colorfr': 'Saumon', 'color1': '#FFE4C4', 'color2': '', 'grade': '5a', 'name': 'Dièdre or alive', 'openedby': 'Jennifer', 'opendate': 'oct.-19', 'notes': ''},
        {'id': '', 'routenum': '76', 'line': '18', 'colorfr': 'Jaune', 'color1': '#FFFF00', 'color2': '', 'grade': '5c', 'name': 'Jauniligne', 'openedby': 'Sebastiao', 'opendate': 'oct.-19', 'notes': ''},
        {'id': '', 'routenum': '77', 'line': '18', 'colorfr': 'Blanc', 'color1': '', 'color2': '', 'grade': '6a+ ?', 'name': '', 'openedby': 'Davidski', 'opendate': 'dec.-21', 'notes': ''},
        {'id': '', 'routenum': '78', 'line': '18', 'colorfr': 'Orange', 'color1': '', 'color2': '', 'grade': '5c', 'name': '', 'openedby': 'Franck', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '79', 'line': '18', 'colorfr': 'Bleu marbré', 'color1': '', 'color2': '', 'grade': '6c', 'name': '', 'openedby': 'Franck', 'opendate': 'oct.-18', 'notes': 'sans colonnettes'},
        {'id': '', 'routenum': '80', 'line': '19', 'colorfr': 'Saumon', 'color1': '', 'color2': '', 'grade': '5a+', 'name': '', 'openedby': '', 'opendate': 'juin-18', 'notes': ''},
        {'id': '', 'routenum': '81', 'line': '19', 'colorfr': 'Bleu', 'color1': '', 'color2': '', 'grade': '5b+', 'name': 'La coincée', 'openedby': 'Jérôme', 'opendate': 'déc.-19', 'notes': ''},
        {'id': '', 'routenum': '82', 'line': '19', 'colorfr': 'Noir', 'color1': '', 'color2': '', 'grade': '5b+', 'name': 'Icosium', 'openedby': 'Djallel', 'opendate': 'oct.-18', 'notes': ''},
        {'id': '', 'routenum': '83', 'line': '19', 'colorfr': 'Vert', 'color1': '#2E8B57', 'color2': '', 'grade': '6a+', 'name': '', 'openedby': 'Franck', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '84', 'line': '20', 'colorfr': 'Vert', 'color1': '#2E8B57', 'color2': '', 'grade': '4c', 'name': '', 'openedby': '', 'opendate': 'juin-18', 'notes': ''},
        {'id': '', 'routenum': '85', 'line': '20', 'colorfr': 'Gris', 'color1': '', 'color2': '', 'grade': '5c ?', 'name': '', 'openedby': 'Nicolas', 'opendate': 'dec.-21', 'notes': ''},
        {'id': '', 'routenum': '86', 'line': '20', 'colorfr': 'Bleu', 'color1': '', 'color2': '', 'grade': '5b+', 'name': 'Clean up', 'openedby': 'Jérôme', 'opendate': 'déc.-19', 'notes': ''},
        {'id': '', 'routenum': '87', 'line': '20', 'colorfr': 'Jaune', 'color1': '', 'color2': '', 'grade': '5b+', 'name': '', 'openedby': '', 'opendate': '', 'notes': ''},
        {'id': '', 'routenum': '88', 'line': '20', 'colorfr': 'Marron', 'color1': '', 'color2': '', 'grade': '5c', 'name': '', 'openedby': 'Alex', 'opendate': 'fev-22', 'notes': 'sans vire, prises uniquement'},
        {'id': '', 'routenum': '89', 'line': '20', 'colorfr': 'Orange', 'color1': '', 'color2': '', 'grade': '6b', 'name': '', 'openedby': 'Franck', 'opendate': '', 'notes': ''}]}

if __name__ == '__main__':

    init()


    #library = loadLibraryFromFiles()

    #getOrphanedTracks(library)

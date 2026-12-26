import json
import os
import glob
import random
from datetime import datetime, date, timedelta, timezone
import time
from io import BytesIO
from src.Gym import Gym
from src.RouteSet import RouteSet
from src.User import User, CompetitionClimber, dict_to_user, users_from_db_row, dependent_from_db_row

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

from collections import Counter
import sqlite3 as lite
import uuid
import requests

from flask import Flask, redirect, url_for, session, request, render_template, send_file, jsonify, Response, \
    stream_with_context, copy_current_request_context

import logging


import threading
import logging

# Create a global logging RLock
sql_lock = threading.RLock()

class DatabaseLock:
    def __init__(self, lock):
        self.lock = lock

    def __enter__(self):
        self.lock.acquire()

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.lock.release()

DATA_DIRECTORY = os.getenv('DATA_DIRECTORY')

print("DATA_DIRECTORY="+str(DATA_DIRECTORY))

SPOTIFY_APP_ID = os.getenv('SPOTIFY_APP_ID')

print("SPOTIFY_APP_ID="+str(SPOTIFY_APP_ID))


ENV_VAR = os.getenv('ENV_VAR')

print("ENV_VAR="+str(ENV_VAR))


LINKED_VAR = os.getenv('LINKED_VAR')

print("LINKED_VAR="+str(LINKED_VAR))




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
IMG_TABLE = "images"

MAX_DEPENDENTS_PER_GUARDIAN = 10

# columns copied from competition jsondata so competitions can be queried; jsondata stays complete
# column name -> jsondata key
COMPETITION_COLUMNS = {
    'event_date': 'date',
    'status': 'status',
    'gym_id': 'gym_id',
    'region': 'region',
    'competition_type': 'competition_type',
    'calc_type': 'calc_type',
    'series_key': 'series_key',
    'registration_mode': 'registration_mode',
    'audience': 'audience',
}

def init():
    logging.info('initializing skala_db...')


    if not os.path.exists(DATA_DIRECTORY):
        os.makedirs(DATA_DIRECTORY)


    if os.path.exists(DATA_DIRECTORY):
        db = lite.connect(COMPETITIONS_DB)

        # ptype 0-public
        cursor = db.cursor()

        cursor.execute('''CREATE TABLE if not exists ''' + COMPETITIONS_TABLE + '''(
                       id text NOT NULL UNIQUE, 
                       added_at DATETIME DEFAULT CURRENT_TIMESTAMP not null, 
                       jsondata json)''')

        existing_columns = {row[1] for row in cursor.execute('PRAGMA table_info(' + COMPETITIONS_TABLE + ')')}
        for column in COMPETITION_COLUMNS:
            if column not in existing_columns:
                cursor.execute('ALTER TABLE ' + COMPETITIONS_TABLE + ' ADD COLUMN ' + column + ' TEXT')
                logging.info('added column ' + column + ' to ' + COMPETITIONS_TABLE)

        cursor.execute('''CREATE TABLE if not exists ''' + USERS_TABLE + '''(
                       id text NOT NULL UNIQUE, 
                       email text not null, 
                       jsondata integer not null,  
                       added_at DATETIME DEFAULT CURRENT_TIMESTAMP not null)''')

        cursor.execute('''CREATE TABLE if not exists ''' + GYM_TABLE + '''(
                               id text NOT NULL UNIQUE, 
                               routesid text not null, 
                               jsondata json not null, 
                               added_at DATETIME DEFAULT CURRENT_TIMESTAMP not null)''')

        cursor.execute('''CREATE TABLE if not exists ''' + ROUTES_TABLE + '''(
                       id text NOT NULL UNIQUE, 
                       gym_id text NOT NULL, 
                       jsondata json,
                       added_at DEFAULT CURRENT_TIMESTAMP not null)''')

        cursor.execute('''CREATE TABLE if not exists ''' + ROUTES_CLIMBED_TABLE + '''(
                       id text NOT NULL UNIQUE, 
                       competitionId text not null, 
                       climberId text not null, 
                       routes json not null, 
                       added_at DATETIME DEFAULT CURRENT_TIMESTAMP not null)''')

        cursor.execute('''CREATE TABLE if not exists ''' + IMG_TABLE + ''' 
                        (id text not null primary key, 
                        picture BLOB not null, 
                        source TEXT not null)''')

        db.commit()
        #add_testing_data()

        #print('loading routes from  ' + COMPETITIONS_DB)
        #routes = add_nanterre_routes()


        #user_authenticated_fb("c1", "Bob Mob", "bob@mob.com",
         #                  "https://platform-lookaside.fbsbx.com/platform/profilepic/?asid=10224632176365169&height=50&width=50&ext=1648837065&hash=AeTqQus7FdgHfkpseKk")

        #user_authenticated_fb("c1", "Bob Mob2", "bob@mob.com",
         #                  "https://platform-lookaside.fbsbx.com/platform/profilepic/?asid=10224632176365169&height=50&width=50&ext=1648837065&hash=AeTqQus7FdgHfkpseKk")

        #user_authenticated_fb("c2", "Mary J", "mary@j.com",
         #                  "https://platform-lookaside.fbsbx.com/platform/profilepic/?asid=10224632176365169&height=50&width=50&ext=1648837065&hash=AeTqQus7FdgHfkpseKk")


        print('created ' + COMPETITIONS_DB)
    


def _competition_column_values(competition):
    values = []
    for key in COMPETITION_COLUMNS.values():
        value = competition.get(key)
        values.append(None if value is None else str(value))
    return values


def _add_competition(compId, competition):
    if compId is None:
        compId = str(uuid.uuid4().hex)

    columns = list(COMPETITION_COLUMNS)
    with DatabaseLock(sql_lock):
        db = lite.connect(COMPETITIONS_DB)
        cursor = db.cursor()

        cursor.execute("INSERT INTO " + COMPETITIONS_TABLE +
                       "(id, jsondata, added_at, " + ", ".join(columns) + ") VALUES" +
                       " (?, ?, datetime('now'), " + ", ".join("?" for _ in columns) + ") ",
                       [compId, json.dumps(competition)] + _competition_column_values(competition))
        db.commit()
        db.close()
        logging.info('competition added: '+str(compId))
    


#internal method.. not locked!!!
# used when saving competiton details in admin
def _update_competition(compId, competition):

    if compId is None:
        raise ValueError("cannot update competition with None key");
    db = lite.connect(COMPETITIONS_DB)

    cursor = db.cursor()

    assignments = ", ".join(column + "=?" for column in COMPETITION_COLUMNS)
    cursor.execute("update  " + COMPETITIONS_TABLE + " set jsondata=?, " + assignments + " where id=?  ",
                   [json.dumps(competition)] + _competition_column_values(competition) + [compId])

    #logging.info('updated competition: '+str(compId))
    db.commit()
    db.close()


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


def get_competitions_for_email(email):
    email = email.lower()
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    count = 0
    cursor.execute("SELECT DISTINCT json_extract(competitions.jsondata,'$.id') FROM competitions, json_tree(competitions.jsondata, '$.climbers') WHERE json_tree.key='email' AND json_tree.value=? order by added_at desc", [email])

    # Extract the competition ids from the query results
    competition_ids = [row[0] for row in cursor.fetchall()]

    return competition_ids


def count_competitions_by_added_by(added_by):
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    row = cursor.execute(
        '''SELECT COUNT(*) FROM ''' + COMPETITIONS_TABLE + '''
           WHERE lower(trim(json_extract(jsondata, '$.added_by'))) = lower(trim(?));''',
        [added_by],
    ).fetchone()
    db.close()
    return row[0]


def get_all_competitions():
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    count = 0
    rows = cursor.execute(
        '''SELECT jsondata FROM ''' + COMPETITIONS_TABLE + ''' order by added_at desc ;''')

    comps = {}
    if rows is not None and rows.arraysize > 0:
        for row in rows.fetchall():
            comp = row[0]
            comp = json.loads(row[0])
            comps[comp['id']] = comp

    return comps


# filters: column name -> value (only COMPETITION_COLUMNS); dates are inclusive ISO strings
def get_competitions_filtered(date_from=None, date_to=None, **filters):
    conditions = []
    params = []
    for column, value in filters.items():
        if column not in COMPETITION_COLUMNS:
            raise ValueError('cannot filter competitions by ' + str(column))
        if value is None:
            continue
        conditions.append(column + '=?')
        params.append(value)
    if date_from is not None:
        conditions.append('event_date>=?')
        params.append(date_from)
    if date_to is not None:
        conditions.append('event_date<=?')
        params.append(date_to)

    where = (' WHERE ' + ' AND '.join(conditions)) if conditions else ''
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    rows = cursor.execute('SELECT jsondata FROM ' + COMPETITIONS_TABLE + where + ' ORDER BY event_date', params).fetchall()
    db.close()

    comps = {}
    for row in rows:
        comp = json.loads(row[0])
        comps[comp['id']] = comp
    return comps


def get_series_keys():
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    rows = cursor.execute('SELECT DISTINCT series_key FROM ' + COMPETITIONS_TABLE +
                          ' WHERE series_key IS NOT NULL ORDER BY series_key').fetchall()
    db.close()
    return [row[0] for row in rows]


def _competition_table_columns(cursor):
    return [row[1] for row in cursor.execute('PRAGMA table_info(' + COMPETITIONS_TABLE + ')')]


# raw table access for the app admin competitions page
def admin_list_competition_rows(json_search=None):
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    columns = [c for c in _competition_table_columns(cursor) if c != 'jsondata']
    sql = 'SELECT ' + ', '.join(columns) + ', jsondata FROM ' + COMPETITIONS_TABLE
    params = []
    if json_search:
        sql += ' WHERE jsondata LIKE ? OR id LIKE ?'
        params = ['%' + json_search + '%'] * 2
    rows = cursor.execute(sql + ' ORDER BY added_at DESC', params).fetchall()
    db.close()

    result = []
    for row in rows:
        item = dict(zip(columns, row[:-1]))
        raw = row[-1]
        item['json_size'] = len(raw) if raw is not None else 0
        try:
            comp = json.loads(raw) if raw is not None else {}
        except (TypeError, ValueError):
            comp = None
        if isinstance(comp, dict):
            item['name'] = comp.get('name')
            item['gym'] = comp.get('gym')
            climbers = comp.get('climbers')
            item['climbers_count'] = len(climbers) if isinstance(climbers, (dict, list)) else 0
            item['out_of_sync'] = [column for column, key in COMPETITION_COLUMNS.items()
                                   if item.get(column) != (None if comp.get(key) is None else str(comp.get(key)))]
            item['json_id_mismatch'] = comp.get('id') != item['id']
            item['json_invalid'] = False
        else:
            item.update(name=None, gym=None, climbers_count=0, out_of_sync=[], json_id_mismatch=False, json_invalid=True)
        result.append(item)
    return result


def admin_get_competition_row(comp_id):
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    columns = _competition_table_columns(cursor)
    row = cursor.execute('SELECT ' + ', '.join(columns) + ' FROM ' + COMPETITIONS_TABLE + ' WHERE id=?',
                         [comp_id]).fetchone()
    db.close()
    return dict(zip(columns, row)) if row is not None else None


# columns: column name -> value (None = NULL); jsondata: raw JSON string or None to leave unchanged
def admin_update_competition_row(comp_id, columns, jsondata=None):
    if jsondata is not None:
        parsed = json.loads(jsondata)
        if not isinstance(parsed, dict):
            raise ValueError('jsondata must be a JSON object')
        if parsed.get('id') != comp_id:
            raise ValueError('jsondata.id must equal the row id ' + comp_id)

    with DatabaseLock(sql_lock):
        db = lite.connect(COMPETITIONS_DB)
        try:
            cursor = db.cursor()
            allowed = set(_competition_table_columns(cursor)) - {'id', 'jsondata'}
            unknown = [c for c in columns if c not in allowed]
            if unknown:
                raise ValueError('unknown or read-only columns: ' + ', '.join(unknown))

            assignments = [column + '=?' for column in columns]
            params = list(columns.values())
            if jsondata is not None:
                assignments.append('jsondata=?')
                params.append(jsondata)
            if not assignments:
                return 0
            cursor.execute('UPDATE ' + COMPETITIONS_TABLE + ' SET ' + ', '.join(assignments) + ' WHERE id=?',
                           params + [comp_id])
            db.commit()
            return cursor.rowcount
        finally:
            db.close()


USER_REDACTED_VALUE = '***redacted***'
_USER_REDACTED_KEYS = ('password',)
# competition ids every user gets by default; not real permissions
_PLACEHOLDER_COMPETITION_IDS = ('abc', 'def')


def _user_table_columns(cursor):
    return [row[1] for row in cursor.execute('PRAGMA table_info(' + USERS_TABLE + ')')]


def _count_by(cursor, sql):
    return {key: count for key, count in cursor.execute(sql)}


# raw table access for the app admin users page
def admin_list_user_rows(json_search=None):
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    columns = [c for c in _user_table_columns(cursor) if c != 'jsondata']
    sql = 'SELECT ' + ', '.join(columns) + ', jsondata FROM ' + USERS_TABLE
    params = []
    if json_search:
        sql += ' WHERE jsondata LIKE ? OR id LIKE ? OR email LIKE ?'
        params = ['%' + json_search + '%'] * 3
    rows = cursor.execute(sql + ' ORDER BY added_at DESC', params).fetchall()

    email_counts = _count_by(cursor, "SELECT lower(trim(email)), count(*) FROM " + USERS_TABLE +
                             " WHERE trim(email) != '' GROUP BY lower(trim(email))")
    registrations = _count_by(cursor, "SELECT j.key, count(*) FROM " + COMPETITIONS_TABLE +
                              ", json_each(" + COMPETITIONS_TABLE + ".jsondata, '$.climbers') j"
                              " WHERE json_valid(" + COMPETITIONS_TABLE + ".jsondata) GROUP BY j.key")
    activities = _count_by(cursor, 'SELECT user_id, count(*) FROM activities GROUP BY user_id')
    db.close()

    result = []
    for row in rows:
        item = dict(zip(columns, row[:-1]))
        raw = row[-1]
        item['json_size'] = len(raw) if raw is not None else 0
        item['registrations'] = registrations.get(item['id'], 0)
        item['activities'] = activities.get(item['id'], 0)
        email_key = (item.get('email') or '').strip().lower()
        item['same_email_rows'] = email_counts.get(email_key, 0) if email_key else 0
        try:
            user = json.loads(raw) if raw is not None else {}
        except (TypeError, ValueError):
            user = None
        if isinstance(user, dict):
            permissions = user.get('permissions') if isinstance(user.get('permissions'), dict) else {}
            comps = [c for c in (permissions.get('competitions') or []) if c not in _PLACEHOLDER_COMPETITION_IDS]
            item.update(
                json_email=user.get('email'),
                firstname=user.get('firstname'),
                lastname=user.get('lastname'),
                name=user.get('name') or user.get('fullname') or user.get('gname'),
                club=user.get('club'),
                account_type=user.get('account_type') or 'standard',
                auth_provider=user.get('auth_provider'),
                is_confirmed=user.get('is_confirmed') is True,
                godmode=bool(permissions.get('godmode') or user.get('isgod')),
                general_permissions=','.join(permissions.get('general') or []),
                competition_permissions=len(comps),
                gym_permissions=len(permissions.get('gyms') or []),
                json_id_mismatch=user.get('id') != item['id'],
                email_mismatch=(user.get('email') or '').strip().lower() != email_key,
                json_invalid=False,
            )
        else:
            item.update(json_email=None, firstname=None, lastname=None, name=None, club=None,
                        account_type=None, auth_provider=None, is_confirmed=False, godmode=False,
                        general_permissions='', competition_permissions=0, gym_permissions=0,
                        json_id_mismatch=False, email_mismatch=False, json_invalid=True)
        result.append(item)
    return result


def _redact_user_json(raw):
    try:
        user = json.loads(raw)
    except (TypeError, ValueError):
        return raw
    if not isinstance(user, dict):
        return raw
    for key in _USER_REDACTED_KEYS:
        if user.get(key):
            user[key] = USER_REDACTED_VALUE
    return json.dumps(user)


def admin_get_user_row(user_id):
    """Raw climbers row (password redacted) plus what else in the DB references this user id."""
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    columns = _user_table_columns(cursor)
    row = cursor.execute('SELECT ' + ', '.join(columns) + ' FROM ' + USERS_TABLE + ' WHERE id=?',
                         [user_id]).fetchone()
    if row is None:
        db.close()
        return None, None
    item = dict(zip(columns, row))
    raw = item.get('jsondata')
    item['jsondata'] = _redact_user_json(raw)

    registered = cursor.execute(
        "SELECT c.id, json_extract(c.jsondata, '$.name'), json_extract(c.jsondata, '$.date') FROM " +
        COMPETITIONS_TABLE + " c WHERE json_valid(c.jsondata) AND json_type(c.jsondata, '$.climbers.\"' || ? || '\"') IS NOT NULL"
        " ORDER BY 3 DESC", [user_id]).fetchall()

    try:
        user = json.loads(raw)
        permitted_ids = [c for c in (user.get('permissions') or {}).get('competitions') or []
                         if c not in _PLACEHOLDER_COMPETITION_IDS]
    except (TypeError, ValueError, AttributeError):
        permitted_ids = []
    permitted = []
    for comp_id in permitted_ids:
        found = cursor.execute("SELECT json_extract(jsondata, '$.name'), json_extract(jsondata, '$.date') FROM " +
                               COMPETITIONS_TABLE + " WHERE id=?", [comp_id]).fetchone()
        permitted.append({'id': comp_id, 'name': found[0] if found else None,
                          'date': found[1] if found else None, 'exists': found is not None})

    email = (item.get('email') or '').strip().lower()
    same_email = []
    if email:
        same_email = [{'id': r[0], 'email': r[1], 'added_at': r[2], 'name': r[3], 'is_confirmed': r[4] == 1}
                      for r in cursor.execute(
                          "SELECT id, email, added_at, json_extract(jsondata, '$.name'), json_extract(jsondata, '$.is_confirmed') FROM " +
                          USERS_TABLE + " WHERE lower(trim(email))=? AND id != ? ORDER BY added_at", [email, user_id])]

    references = {
        'registered_competitions': [{'id': r[0], 'name': r[1], 'date': r[2]} for r in registered],
        'permitted_competitions': permitted,
        'activities': cursor.execute('SELECT count(*) FROM activities WHERE user_id=?', [user_id]).fetchone()[0],
        'journeys': cursor.execute('SELECT count(*) FROM journeys WHERE user_id=?', [user_id]).fetchone()[0],
        'routes_climbed': cursor.execute('SELECT count(*) FROM routes_climbed WHERE climberId=?', [user_id]).fetchone()[0],
        'same_email_rows': same_email,
    }
    db.close()
    return item, references


# columns: column name -> value (None = NULL); jsondata: raw JSON string or None to leave unchanged.
# Redacted values in jsondata are restored from the stored row.
def admin_update_user_row(user_id, columns, jsondata=None):
    if jsondata is not None:
        parsed = json.loads(jsondata)
        if not isinstance(parsed, dict):
            raise ValueError('jsondata must be a JSON object')
        if parsed.get('id') != user_id:
            raise ValueError('jsondata.id must equal the row id ' + user_id)

    with DatabaseLock(sql_lock):
        db = lite.connect(COMPETITIONS_DB)
        try:
            cursor = db.cursor()
            allowed = set(_user_table_columns(cursor)) - {'id', 'jsondata'}
            unknown = [c for c in columns if c not in allowed]
            if unknown:
                raise ValueError('unknown or read-only columns: ' + ', '.join(unknown))
            if 'email' in columns and columns['email'] is None:
                raise ValueError('email cannot be NULL')

            if jsondata is not None:
                current = cursor.execute('SELECT jsondata FROM ' + USERS_TABLE + ' WHERE id=?', [user_id]).fetchone()
                if current is None:
                    return 0
                try:
                    stored = json.loads(current[0])
                except (TypeError, ValueError):
                    stored = {}
                for key in _USER_REDACTED_KEYS:
                    if parsed.get(key) == USER_REDACTED_VALUE:
                        if isinstance(stored, dict) and stored.get(key):
                            parsed[key] = stored[key]
                        else:
                            parsed.pop(key)
                jsondata = json.dumps(parsed)

            assignments = [column + '=?' for column in columns]
            params = list(columns.values())
            if jsondata is not None:
                assignments.append('jsondata=?')
                params.append(jsondata)
            if not assignments:
                return 0
            cursor.execute('UPDATE ' + USERS_TABLE + ' SET ' + ', '.join(assignments) + ' WHERE id=?',
                           params + [user_id])
            db.commit()
            return cursor.rowcount
        finally:
            db.close()


# deletes exactly the climbers row with this primary id; references elsewhere are left untouched
def admin_delete_user_row(user_id):
    with DatabaseLock(sql_lock):
        db = lite.connect(COMPETITIONS_DB)
        try:
            cursor = db.cursor()
            cursor.execute('DELETE FROM ' + USERS_TABLE + ' WHERE id=?', [user_id])
            if cursor.rowcount > 1:
                db.rollback()
                raise ValueError(f'refusing to delete {cursor.rowcount} rows for id {user_id}')
            db.commit()
            return cursor.rowcount
        finally:
            db.close()


_MERGE_PERMISSION_LISTS = ('general', 'users', 'competitions', 'gyms')


def admin_merge_users(source_id, target_id, dry_run=True, delete_source=False):
    """Re-points everything referencing source_id (competition registrations, routes_climbed, activities,
    journeys, dependents' guardian_id) to target_id and adds the source's permissions to the target.
    Competitions where both are registered are reported as conflicts and left untouched.
    The source row is deleted only when delete_source is set and there are no conflicts."""
    if not source_id or not target_id:
        raise ValueError('source and target ids are required')
    if source_id == target_id:
        raise ValueError('source and target must be different users')

    with DatabaseLock(sql_lock):
        db = lite.connect(COMPETITIONS_DB)
        try:
            cursor = db.cursor()
            users = {}
            for uid in (source_id, target_id):
                found = cursor.execute('SELECT jsondata FROM ' + USERS_TABLE + ' WHERE id=?', [uid]).fetchone()
                if found is None:
                    raise ValueError('user not found: ' + uid)
                try:
                    users[uid] = json.loads(found[0])
                except (TypeError, ValueError):
                    raise ValueError('invalid jsondata for user ' + uid)
                if not isinstance(users[uid], dict):
                    raise ValueError('invalid jsondata for user ' + uid)
                if users[uid].get('account_type') == 'supervised':
                    raise ValueError('cannot merge supervised account ' + uid)
            source, target = users[source_id], users[target_id]

            report = {'competitions': [], 'conflicts': [], 'routes_climbed': 0, 'activities': 0, 'journeys': 0,
                      'dependents': 0, 'permissions_added': 0, 'password_copied': False, 'source_deleted': False}

            comps = cursor.execute(
                'SELECT id, jsondata FROM ' + COMPETITIONS_TABLE +
                " WHERE json_valid(jsondata) AND json_type(jsondata, '$.climbers.\"' || ? || '\"') IS NOT NULL",
                [source_id]).fetchall()
            for comp_id, raw in comps:
                comp = json.loads(raw)
                climbers = comp['climbers']
                entry = {'id': comp_id, 'name': comp.get('name'), 'date': comp.get('date')}
                if target_id in climbers:
                    report['conflicts'].append(entry)
                    continue
                # keep insertion order: registered/waiting status is derived from it
                comp['climbers'] = {(target_id if k == source_id else k): v for k, v in climbers.items()}
                if isinstance(comp['climbers'][target_id], dict):
                    comp['climbers'][target_id]['id'] = target_id
                report['competitions'].append(entry)
                cursor.execute('UPDATE ' + COMPETITIONS_TABLE + ' SET jsondata=? WHERE id=?', [json.dumps(comp), comp_id])

            for table, column in (('routes_climbed', 'climberId'), ('activities', 'user_id'), ('journeys', 'user_id')):
                cursor.execute(f'UPDATE {table} SET {column}=? WHERE {column}=?', [target_id, source_id])
                report[table] = cursor.rowcount

            dependents = cursor.execute('SELECT id, jsondata FROM ' + USERS_TABLE +
                                        " WHERE json_valid(jsondata) AND json_extract(jsondata, '$.guardian_id') = ?",
                                        [source_id]).fetchall()
            for dep_id, raw in dependents:
                dep = json.loads(raw)
                dep['guardian_id'] = target_id
                cursor.execute('UPDATE ' + USERS_TABLE + ' SET jsondata=? WHERE id=?', [json.dumps(dep), dep_id])
            report['dependents'] = len(dependents)

            source_perms = source.get('permissions') if isinstance(source.get('permissions'), dict) else {}
            target_perms = target.get('permissions') if isinstance(target.get('permissions'), dict) else {}
            for key in _MERGE_PERMISSION_LISTS:
                merged = list(target_perms.get(key) or [])
                for item in source_perms.get(key) or []:
                    if item not in merged and item not in _PLACEHOLDER_COMPETITION_IDS:
                        merged.append(item)
                        report['permissions_added'] += 1
                if merged or key in target_perms:
                    target_perms[key] = merged
            if source_perms.get('godmode') and not target_perms.get('godmode'):
                target_perms['godmode'] = True
                report['permissions_added'] += 1
            target['permissions'] = target_perms

            if source.get('password') and not target.get('password'):
                target['password'] = source['password']
                report['password_copied'] = True

            cursor.execute('UPDATE ' + USERS_TABLE + ' SET jsondata=? WHERE id=?', [json.dumps(target), target_id])

            if delete_source and not report['conflicts']:
                cursor.execute('DELETE FROM ' + USERS_TABLE + ' WHERE id=?', [source_id])
                report['source_deleted'] = cursor.rowcount == 1

            if dry_run:
                db.rollback()
                report['source_deleted'] = False
            else:
                db.commit()
            return report
        finally:
            db.close()


def get_all_gyms():
    return _get_gyms()


def update_user_fields(climber_id, fields_dict):
    """Patch specific fields on an existing user record without touching auth credentials."""
    user = get_user(climber_id)
    if user is None:
        logging.warning(f"update_user_fields: user {climber_id} not found, skipping")
        return
    user.update(fields_dict)
    _update_user(
        climber_id,
        user.get('email', ''),
        user.to_dict() if isinstance(user, User) else user,
    )


def get_user(id):
    """
    Retrieve a user by ID.
    
    Args:
        id: User ID (UUID)
        
    Returns:
        User object or None if not found
    """
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    one = cursor.execute(
        '''SELECT id, email, jsondata, added_at FROM ''' + USERS_TABLE + ''' where id=? LIMIT 1;''',[id])
    row = one.fetchone()
    db.close()

    if row is None:
        return None

    try:
        return users_from_db_row(row[0], row[1], row[2], row[3])
    except ValueError as e:
        logging.error(f"Error creating User object for id {id}: {e}")
        return None



def get_user_by_email(email):
    """
    Retrieve a user by email. Excludes supervised accounts.
    
    Args:
        email: Email address
        
    Returns:
        User object or None if not found
    """
    method_start_time = time.time()
    if email is None:
        return None

    email = email.lower().strip()
    if email == "":
        return None

    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()

    one = cursor.execute(
        '''
        SELECT id, email, jsondata, added_at
        FROM ''' + USERS_TABLE + '''
        WHERE lower(email) = ?
          AND coalesce(json_extract(jsondata, '$.account_type'), 'standard') != 'supervised'
        LIMIT 1;
        ''',
        [email]
    ).fetchone()
    db.close()

    if one is None:
        return None

    try:
        return users_from_db_row(one[0], one[1], one[2], one[3])
    except ValueError as e:
        logging.error(f"Error creating User object for email {email}: {e}")
        return None


def get_users_by_gym_id(gym_id):
    """
    Get all users associated with a specific gym.
    
    Args:
        gym_id: Gym ID
        
    Returns:
        List of User objects
    """
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    rows = cursor.execute(
        '''SELECT id, email, jsondata, added_at FROM ''' + USERS_TABLE + ''' where json_extract(jsondata, '$.gymid')=? ;''', [gym_id])

    users = []
    if rows is not None and rows.arraysize > 0:
        for row in rows.fetchall():
            try:
                user = users_from_db_row(row[0], row[1], row[2], row[3])
                users.append(user)
            except ValueError as e:
                logging.error(f"Error creating User object for gym {gym_id}: {e}")
                continue
    db.close()
    return users


def get_all_user_emails():

    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    count = 0
    rows = cursor.execute(
        '''SELECT email FROM ''' + USERS_TABLE + ''' order by email ;''')
    emails = []
    if rows is not None and rows.arraysize > 0:
        for row in rows.fetchall():
            emails.append(row[0])
    return emails


def get_all_users():
    """
    Retrieve all users in the database.
    
    Returns:
        List of User objects
    """
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    rows = cursor.execute(
        '''SELECT id, email, jsondata, added_at FROM ''' + USERS_TABLE )

    users = []
    if rows is not None and rows.arraysize > 0:
        for row in rows.fetchall():
            try:
                user = users_from_db_row(row[0], row[1], row[2], row[3])
                users.append(user)
            except ValueError as e:
                logging.error(f"Error creating User object for id {row[0]}: {e}")
                continue
    db.close()
    return users


def search_all_users(search_string):
    """
    Search users by name, firstname, lastname, nick, or email.
    
    Args:
        search_string: Search term
        
    Returns:
        List of User objects (max 10 results)
    """
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()

    fields = ["lower(trim(json_extract(jsondata, '$.fullname')))",
              "lower(trim(json_extract(jsondata, '$.firstname')))",
              "lower(trim(json_extract(jsondata, '$.lastname')))",
              "lower(trim(json_extract(jsondata, '$.nick')))",
              "lower(trim(email))"]
    term = search_string.strip().lower()
    escaped = term.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')

    # Rank exact matches (or exact email local part) first, then prefixes, so that
    # short names like "Luc" are not pushed out of the result limit by "Lucas"/"Lucie".
    # Only confirmed users are returned: unconfirmed accounts are hidden from permission lists.
    query = '''
    SELECT id, email, jsondata, added_at FROM ''' + USERS_TABLE + '''
    WHERE (''' + ' OR '.join(f"{f} LIKE :contains ESCAPE '\\'" for f in fields) + ''')
    AND json_extract(jsondata, '$.is_confirmed') = true
    ORDER BY CASE
        WHEN ''' + ' OR '.join(f"{f} = :term" for f in fields) + ''' OR ''' + fields[4] + ''' LIKE :prefix || '@%' ESCAPE '\\' THEN 0
        WHEN ''' + ' OR '.join(f"{f} LIKE :prefix || '%' ESCAPE '\\'" for f in fields) + ''' THEN 1
        ELSE 2 END
    LIMIT 10;
    '''

    rows = cursor.execute(query, {'contains': f'%{escaped}%', 'prefix': escaped, 'term': term})
    
    users = []
    if rows is not None:
        for row in rows.fetchall():
            try:
                user = users_from_db_row(row[0], row[1], row[2], row[3])
                users.append(user)
            except ValueError as e:
                logging.error(f"Error creating User object during search: {e}")
                continue
    db.close()
    return users




def get_users_with_competition_id(competition_id):
    # Connect to the database
    conn = lite.connect(COMPETITIONS_DB)
    cursor = conn.cursor()

    # Enable the JSON1 extension
    #conn.enable_load_extension(True)
    #conn.execute('SELECT load_extension("mod_spatialite")')
    
    # Query to retrieve users with the specified competition ID in their permissions
    query = """
    SELECT climbers.id, climbers.jsondata
    FROM climbers, json_tree(climbers.jsondata, '$.permissions.competitions')
    WHERE json_tree.value = ?
    """
    cursor.execute(query, (competition_id,))
    users = cursor.fetchall()

    filtered_users = [_user_dict_with_row_id(row_id, raw) for row_id, raw in users]

    # Close the database connection
    conn.close()

    return filtered_users


def get_users_with_gym_id(gym_id):
    """Return user dicts whose permissions.gyms list contains gym_id."""
    conn = lite.connect(COMPETITIONS_DB)
    try:
        rows = conn.execute("""
            SELECT DISTINCT climbers.id, climbers.jsondata
            FROM climbers, json_each(climbers.jsondata, '$.permissions.gyms')
            WHERE json_each.value = ?
        """, (gym_id,)).fetchall()
    finally:
        conn.close()
    return [_user_dict_with_row_id(row_id, raw) for row_id, raw in rows]


def _user_dict_with_row_id(row_id, raw):
    """User JSON whose id is the climbers.id column (jsondata.id can be stale on copied rows)."""
    user = json.loads(raw)
    user['id'] = row_id
    return user



def get_all_competition_ids():
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    count = 0
    rows = cursor.execute(
        '''SELECT id FROM ''' + COMPETITIONS_TABLE + ''' ;''')
    ids = []
    if rows is not None and rows.arraysize > 0:
        for row in rows.fetchall():
            ids.append(row[0])
    return ids






# need to check so that anonymous user registering for a competition
#  is not able to overwrite an actual user
def upsert_user(user):
    """
    Upsert a user (insert if new, update if exists by email).
    
    Args:
        user: User object or dict with at least 'email' field
        
    Returns:
        User object representing the stored user (or None on error)
    """
    method_start_time = time.time() 
    
    try:
        sql_lock.acquire()
        
        # Convert User object to dict if needed
        if isinstance(user, User):
            user_dict = user.to_storage_dict()
            email = user.email
        else:
            user_dict = user
            email = user.get('email')

        if email is None or email.strip() == '':
            logging.warning("upsert_user called with empty/None email, skipping")
            return None
            
        email = email.lower()
        existing_user = get_user_by_email(email)
        
        if existing_user is None:
            _add_user(None, email, user_dict)
            logging.info(f'Added user with email {email}')
            # Return the newly added user
            return get_user_by_email(email)
        else:
            # Merge new data into existing user
            existing_dict = existing_user.to_storage_dict()
            existing_dict.update(user_dict)
            _update_user(existing_user.id, email, existing_dict)
            logging.info(f'Updated user with email {email}')
            # Return the updated user
            return get_user_by_email(email)
            
    except Exception as e:
        logging.error(f"Error in upsert_user for email {email}: {e}")
        return None
    finally:
        sql_lock.release()
        method_duration = time.time() - method_start_time
        logging.info(f'upsert_user completed for email {email} in {method_duration:.4f}s')




def get_dependents(guardian_id):
    """
    Get all supervised dependents for a guardian user.
    
    Args:
        guardian_id: Guardian user ID
        
    Returns:
        List of User objects (supervised accounts)
    """
    if guardian_id is None:
        return []
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    rows = cursor.execute(
        '''SELECT id, jsondata, added_at FROM ''' + USERS_TABLE +
        ''' WHERE json_extract(jsondata, '$.guardian_id') = ? 
            AND json_extract(jsondata, '$.account_type') = 'supervised' ;''',
        [guardian_id])
    dependents = []
    if rows is not None:
        for row in rows.fetchall():
            try:
                # Use dependent_from_db_row which expects no email in the result
                dependent = dependent_from_db_row(row[0], row[1], row[2])
                dependents.append(dependent)
            except ValueError as e:
                logging.error(f"Error creating dependent User object for id {row[0]}: {e}")
                continue
    db.close()
    return dependents


def create_dependent(guardian_id, firstname, lastname, dob, sex, gymid=None, club=None):
    """
    Create a supervised dependent account linked to a guardian.
    
    Args:
        guardian_id: Guardian user ID
        firstname: Dependent's first name
        lastname: Dependent's last name
        dob: Date of birth
        sex: Sex ('M' or 'F')
        gymid: Home gym ID (optional)
        club: Club name (optional)
        
    Returns:
        User object (supervised account)
        
    Raises:
        ValueError: If validation fails
    """
    if guardian_id is None:
        raise ValueError('Guardian ID cannot be None')
    if firstname is None or firstname.strip() == '':
        raise ValueError('First name is required')
    if lastname is None or lastname.strip() == '':
        raise ValueError('Last name is required')
    if dob is None:
        raise ValueError('Date of birth is required')
    if sex not in ('M', 'F'):
        raise ValueError('Sex must be M or F')

    # Verify guardian exists and is a standard account
    guardian = get_user(guardian_id)
    if guardian is None:
        raise ValueError('Guardian user not found')
    if guardian.is_dependent():
        raise ValueError('A supervised account cannot be a guardian')

    # Check max dependents limit
    existing = get_dependents(guardian_id)
    if len(existing) >= MAX_DEPENDENTS_PER_GUARDIAN:
        raise ValueError(f'Maximum of {MAX_DEPENDENTS_PER_GUARDIAN} dependents reached')

    dependent_id = str(uuid.uuid4().hex)
    name = firstname.strip() + ' ' + lastname.strip()
    
    # Create User object directly (easier than dict and then converting)
    dependent = User(
        id=dependent_id,
        email='',  # Supervised accounts have no email
        firstname=firstname.strip(),
        lastname=lastname.strip(),
        fullname=name,
        name=name,
        dob=dob,
        sex=sex,
        gymid=gymid or '',
        club=club or '',
        category='',
        nick='',
        role='',
        isgod=False,
        permissions=User.generate_permissions(),
        account_type='supervised',
        guardian_id=guardian_id,
        added_at=datetime.now(timezone.utc).isoformat(),
        updated_at=datetime.now(timezone.utc).isoformat()
    )

    try:
        sql_lock.acquire()
        # _add_user now accepts User or dict, converts to dict for storage
        _add_user(dependent_id, '', dependent.to_storage_dict())
        logging.info(f'Created supervised dependent {dependent_id} for guardian {guardian_id}')
    finally:
        sql_lock.release()

    return dependent


def update_dependent(dependent_id, guardian_id, **kwargs):
    """
    Update a supervised dependent. Only the owning guardian can update.
    
    Args:
        dependent_id: Dependent user ID
        guardian_id: Guardian user ID (authorization check)
        **kwargs: Fields to update (firstname, lastname, dob, sex, gymid, club)
        
    Returns:
        User object (updated dependent)
        
    Raises:
        ValueError: If validation fails or not authorized
    """
    if dependent_id is None or guardian_id is None:
        raise ValueError('Dependent ID and Guardian ID are required')

    dependent = get_user(dependent_id)
    if dependent is None:
        raise ValueError('Dependent not found')
    if not dependent.is_dependent():
        raise ValueError('User is not a supervised account')
    if dependent.guardian_id != guardian_id:
        raise ValueError('Not authorized to modify this dependent')

    allowed_fields = ('firstname', 'lastname', 'dob', 'sex', 'gymid', 'club')
    for key, value in kwargs.items():
        if key in allowed_fields and value is not None:
            setattr(dependent, key, value)

    # Update derived fields
    dependent.name = dependent.firstname + ' ' + dependent.lastname
    dependent.fullname = dependent.name
    
    # Ensure account_type and guardian_id are correct
    dependent.account_type = 'supervised'
    dependent.guardian_id = guardian_id
    dependent.email = ''

    if 'sex' in kwargs and kwargs['sex'] not in ('M', 'F'):
        raise ValueError('Sex must be M or F')

    try:
        sql_lock.acquire()
        _update_user(dependent_id, '', dependent.to_storage_dict())
        logging.info(f'Updated supervised dependent {dependent_id}')
    finally:
        sql_lock.release()

    return dependent


def delete_dependent(dependent_id, guardian_id):
    """
    Delete a supervised dependent. Only the owning guardian can delete.
    
    Args:
        dependent_id: Dependent user ID
        guardian_id: Guardian user ID (authorization check)
        
    Raises:
        ValueError: If validation fails or not authorized
    """
    if dependent_id is None or guardian_id is None:
        raise ValueError('Dependent ID and Guardian ID are required')

    dependent = get_user(dependent_id)
    if dependent is None:
        raise ValueError('Dependent not found')
    if not dependent.is_dependent():
        raise ValueError('User is not a supervised account')
    if dependent.guardian_id != guardian_id:
        raise ValueError('Not authorized to delete this dependent')

    try:
        sql_lock.acquire()
        db = lite.connect(COMPETITIONS_DB)
        cursor = db.cursor()
        cursor.execute("DELETE FROM " + USERS_TABLE + " WHERE id = ?", [dependent_id])
        db.commit()
        db.close()
        logging.info(f'Deleted supervised dependent {dependent_id}')
    finally:
        sql_lock.release()


def promote_dependent_to_user(dependent_id, guardian_id, email):
    """
    Promote a supervised dependent to a standard account by adding email.
    
    Args:
        dependent_id: Dependent user ID
        guardian_id: Guardian user ID (authorization check)
        email: New email for the promoted account
        
    Returns:
        User object (promoted account, now standard)
        
    Raises:
        ValueError: If validation fails or email already in use
    """
    if dependent_id is None or guardian_id is None or email is None:
        raise ValueError('Dependent ID, Guardian ID and email are required')

    email = email.lower().strip()
    if not email:
        raise ValueError('Email cannot be empty')

    # Check email not already in use
    existing = get_user_by_email(email)
    if existing is not None:
        raise ValueError('Email already in use by another account')

    dependent = get_user(dependent_id)
    if dependent is None:
        raise ValueError('Dependent not found')
    if not dependent.is_dependent():
        raise ValueError('User is not a supervised account')
    if dependent.guardian_id != guardian_id:
        raise ValueError('Not authorized to promote this dependent')

    # Convert to standard account
    dependent.account_type = 'standard'
    dependent.guardian_id = None
    dependent.email = email

    try:
        sql_lock.acquire()
        db = lite.connect(COMPETITIONS_DB)
        cursor = db.cursor()
        cursor.execute("UPDATE " + USERS_TABLE + " SET email = ?, jsondata = ? WHERE id = ?",
                       [email, json.dumps(dependent.to_storage_dict()), dependent_id])
        db.commit()
        db.close()
        logging.info(f'Promoted supervised dependent {dependent_id} to standard account with email {email}')
    finally:
        sql_lock.release()

    return dependent

# TODO check if user is an object here.. i think it is get_user_by_email returns what?????
def user_authenticated_fb(fid, name, email, picture):
    try:
        sql_lock.acquire()
        email = email.lower()
        user = get_user_by_email(email)
        _common_user_validation(user)
        #db = lite.connect(COMPETITIONS_DB)
        #cursor = db.cursor()
        if user is None:
            newuser = {'fid': fid, 'fname': name, 'email': email, 'fpictureurl': picture }
            _add_user(None, email, newuser)
            _common_user_validation(newuser)
            logging.info('added fb user id ' + str(email))
        else:
            u = {'fid': fid, 'fname': name, 'email': email, 'fpictureurl': picture}
            user.update(u)
            _update_user(user['id'], email, user)
            logging.info('updated user id ' + str(email))
    except Exception as e:
        logging.error(f"Error in user_authenticated_fb for email {email}: {e}")
   
    finally:
        #db.commit()
        #db.close()
        sql_lock.release()
        logging.info("done with user:"+str(email))

# TODO check user object to _update_user call
def user_authenticated_google(name, email, picture):
    try:
        sql_lock.acquire()
        email = email.lower()
        user = get_user_by_email(email)
        _common_user_validation(user)
        #db = lite.connect(COMPETITIONS_DB)
        #cursor = db.cursor()
        if user is None:
            newuser = {'gname': name, 'email': email, 'gpictureurl': picture }
            _common_user_validation(newuser)
            _add_user(None, email, newuser)
            logging.info('added google user id ' + str(email))
        else:
            u = {'gname': name, 'email': email, 'gpictureurl': picture}
            user.update(u)
            _update_user(user['id'], email, user)
            logging.info('updated google user id ' + str(email))
    except Exception as e:
        logging.error(f"Error in user_authenticated_google for email {email}: {e}")
    finally:
        #db.commit()
        #db.close()
        sql_lock.release()
        logging.info("done with user:"+str(email))


def _common_user_validation(user):
    if user is None:
        return

    permissions = user.get('permissions')
    if permissions is None:
        permissions = User.generate_permissions()
        user['permissions'] = permissions





# Add general permission if it already doesn't exist
# user is a user dictionary
# permission is a string
def add_user_permission(user, permission):
    """
    Add a general permission to a user.
    
    Args:
        user: User object or dict
        permission: Permission name to add
        
    Returns:
        User object (updated)
    """
    try:
        sql_lock.acquire()
        
        # Convert User to dict if needed
        if isinstance(user, User):
            user_id = user.id
            user_email = user.email
            user_dict = user.to_storage_dict()
        else:
            user_id = user.get('id')
            user_email = user.get('email')
            user_dict = user

        permissions = user_dict.get('permissions')
        if permissions is None:
            permissions = User.generate_permissions()
            user_dict['permissions'] = permissions

        if permission not in permissions['general']:
            permissions['general'].append(permission)
        
        _update_user(user_id, user_email, user_dict)
        logging.info(f'Added permission "{permission}" to user {user_email}')
        
        # Return updated user from DB
        if user_email:
            return get_user_by_email(user_email)
        else:
            return get_user(user_id)
        
    except Exception as e:
        logging.error(f"Error in add_user_permission for email {user_email}: {e}")
        return None
    finally:
        sql_lock.release()


# modify permission to edit specific competition to a user
def modify_user_permissions_to_competition(user, competition_id, action="ADD"):
    return _modify_user_permissions(user, competition_id, 'competitions', action)


def modify_user_permissions_to_gym(user, gym_id, action="ADD"):
    return _modify_user_permissions(user, gym_id, 'gyms', action)


# modify permission to edit specific competition to a user
def _modify_user_permissions(user, item_id, permission_type, action="ADD"):
    """
    Modify user permissions for a specific item (competition, gym, etc.).
    
    Args:
        user: User object or dict
        item_id: ID of the item (competition_id, gym_id, etc.)
        permission_type: Type of permission ('competitions', 'gyms', 'general', 'users')
        action: "ADD" to add permission, "REMOVE" to remove
        
    Returns:
        User object (updated)
        
    Raises:
        ValueError: If validation fails
    """
    if user is None:
        raise ValueError("User cannot be None")
    
    if action not in ("ADD", "REMOVE"):
        raise ValueError("Unknown action parameter. Only valid values are ADD or REMOVE")
    
    try:
        sql_lock.acquire()
        
        # Convert User to dict if needed
        if isinstance(user, User):
            user_id = user.id
            user_email = user.email
            user_dict = user.to_storage_dict()
        else:
            user_id = user.get('id')
            user_email = user.get('email')
            user_dict = user

        permissions = user_dict.get('permissions')
        if permissions is None:
            permissions = User.generate_permissions()
            user_dict['permissions'] = permissions

        if action == "ADD":
            if item_id not in permissions[permission_type]:
                permissions[permission_type].append(item_id)
                _update_user(user_id, user_email, user_dict)
                logging.info(f'Added permission: user={user_email} type={permission_type} item={item_id}')
        elif action == "REMOVE":
            if item_id in permissions[permission_type]:
                permissions[permission_type].remove(item_id)
                _update_user(user_id, user_email, user_dict)
                logging.info(f'Removed permission: user={user_email} type={permission_type} item={item_id}')

        # Return updated user from DB
        if user_email:
            return get_user_by_email(user_email)
        else:
            return get_user(user_id)
            
    except Exception as e:
        logging.error(f"Error in _modify_user_permissions for user {user_email}: {e}")
        raise
    finally:
        sql_lock.release()


# this overwrites details from competition registration to the main user entry
# these details will be used for next competition registration
# these details are deemed the most recent and correct
# this should not be called when registering an anonmymous user as they could provide any details
# and thus overwrite the actual, confirmed user details
# TODO refactor this as it's easy to make a mistake .. this is users table.. not competition climbers table!
def user_registered_for_competition(climberId, name, firstname, lastname, email, sex, club, gymid, dob):
    email = email.lower()
    user = get_user_by_email(email)

    if climberId is None:
        climberId = str(uuid.uuid4().hex)

    newclimber = {}
    newclimber['id'] = climberId
    #newclimber['name'] = name
    newclimber['firstname'] = firstname
    newclimber['lastname'] = lastname
    newclimber['sex'] = sex
    newclimber['club'] = club
    newclimber['gymid'] = gymid
    newclimber['dob'] = dob

    try:
        sql_lock.acquire()
        if user is None:
            _common_user_validation(newclimber)
            _add_user(climberId, email, newclimber)
            climber = newclimber
            logging.info('added user id ' + str(email))
        else:
            # the email lookup found the row to update; don't retarget it to climberId
            row_id = user.id
            user.update(newclimber)
            _update_user(row_id, email, user)
            logging.info('updated user id ' + str(email))
    except Exception as e:
        logging.error(f"Error in user_registered_for_competition for email {email}: {e}")
 
    finally:
        sql_lock.release()
        logging.info("done with user:"+str(name))
        #return climber



def _add_user(climberId, email, climber):
    if isinstance(climber, User):
        raise ValueError("Expected a dictionary for climber, got User instance")
    
    email = email.lower()
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    if climberId is None:
        climberId = str(uuid.uuid4().hex)
        climber['id'] = climberId
        climber['created_on'] = datetime.now(timezone.utc).isoformat()

    cursor.execute("INSERT  INTO " + USERS_TABLE +
                   "(id, email, jsondata, added_at) " +
                   " values (?, ?, ?, datetime('now')) ",
                   [str(climberId), email, json.dumps(climber)])
    logging.info('added user id ' + str(email))
    db.commit()
    db.close()
    return climber


def _update_user(climberId, email, climber):
    """Overwrite the jsondata of exactly one climbers row, identified by its primary id.

    Never matches by email: several rows can share an email, and matching by email
    used to copy one user's data over all of them.
    """
    if isinstance(climber, User):
        climber = climber.to_storage_dict()
    climberId = climberId or climber.get('id')
    if not climberId:
        raise ValueError(f'_update_user requires a user id (email {email})')
    # the row id is authoritative; keep jsondata.id consistent with it
    climber['id'] = climberId

    db = lite.connect(COMPETITIONS_DB)
    try:
        cursor = db.cursor()
        cursor.execute("UPDATE " + USERS_TABLE + " set jsondata=? where id =? ",
                       [json.dumps(climber), str(climberId)])
        if cursor.rowcount == 0:
            logging.warning(f'_update_user: no user row with id {climberId} (email {email}); nothing updated')
        db.commit()
    finally:
        db.close()

    return climber


def _get_gyms(status=None):
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    count = 0
    rows = cursor.execute(
        '''SELECT jsondata FROM ''' + GYM_TABLE + ''' ;''')

    gyms = {}
    if rows is not None and rows.arraysize > 0:
        for row in rows.fetchall():
            #comp = row[0]
            gym = json.loads(row[0])
            if status is None or gym.get('status') is None or gym.get('status') >= status:
                gyms[gym['id']] = gym

    db.close()
    #for gymid in gyms:
    #    routes = _get_routes(gyms[gymid]['routesid'])
    #    gyms[gymid]['routes'] = routes

    return gyms


def _get_gym(gymid):
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    count = 0
    rows = cursor.execute(
        '''SELECT jsondata FROM ''' + GYM_TABLE + ''' where id=? ;''',[gymid])

    gym = {}
    if rows is not None and rows.arraysize > 0:
        for row in rows.fetchall():
            #comp = row[0]
            gym = json.loads(row[0])
            #gyms[gym['id']] = gym

    db.close()
    #routes = _get_routes(gym['routesid'])
    #gym['routes'] = routes
    return gym


def _get_gyms_by_ids(gym_ids, status=None):
    gyms = {}
    if not gym_ids:
        return gyms

    placeholders = ','.join(['?'] * len(gym_ids))
    query = f'SELECT id, jsondata FROM {GYM_TABLE} WHERE id IN ({placeholders})'

    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    try:
        cursor.execute(query, gym_ids)
        rows = cursor.fetchall()
        for row in rows:
            gym_id, jsondata = row
            gym = json.loads(jsondata)
            if status is None or gym.get('status') == status:
                gyms[gym_id] = gym
    except Exception as e:
        logging.error(f"Error in _get_gyms_by_ids for email : {e}")
 
    finally:
        db.close()

    return gyms



# should gym_id be added to ouput?
def get_routes_by_gym_id(gym_id):
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    count = 0
    rows = cursor.execute(
        '''SELECT id,jsondata FROM ''' + ROUTES_TABLE + ''' where gym_id=? ;''', [gym_id])

    allroutes = {}
    if rows is not None and rows.arraysize > 0:
        for row in rows.fetchall():
            #comp = row[0]
            id = row[0]
            routes = json.loads(row[1])
            routes['id'] = id
            if routes.get('name') is None:
                routes['name'] = ''
            allroutes[routes['id']] = routes

    db.close()
    return allroutes


def get_gym_by_routes_id(routesid):
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    count = 0
    rows = cursor.execute(
        '''select a.jsondata from gyms a, routes b where b.id = ? and a.id=b.gym_id;''', [routesid])

    one = rows.fetchone()
    db.close()
    if one is not None and one[0] is not None:
        return json.loads(one[0])


    return None



def get_gym_by_gym_name(gym_name):
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    count = 0
    rows = cursor.execute(
        '''select jsondata  from gyms where lower(trim(json_extract(jsondata, '$.name'))) like lower(trim(?));''', [gym_name])

    one = rows.fetchone()
    db.close()
    if one is not None and one[0] is not None:
        return json.loads(one[0])


    return None


def search_gym_by_name_address(search_string):
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()

    query = '''
    SELECT jsondata FROM ''' + GYM_TABLE + '''
    WHERE (lower(trim(json_extract(jsondata, '$.name'))) LIKE lower(trim(?)) 
    OR lower(trim(json_extract(jsondata, '$.address'))) LIKE lower(trim(?))) 
    LIMIT 10;
    '''
    
    search_pattern = f'%{search_string}%'
    rows = cursor.execute(query, [search_pattern, search_pattern])
    
    users = []
    if rows is not None:
        for row in rows.fetchall():
            user = json.loads(row[0])
            users.append(user)
    
    return users


def search_gym_by_owner(owner_id):
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()

    query = '''
    SELECT jsondata FROM ''' + GYM_TABLE + '''
    WHERE lower(trim(json_extract(jsondata, '$.added_by'))) = lower(trim(?));
    '''
    
    rows = cursor.execute(query, [owner_id])
    
    gyms = []
    if rows is not None:
        for row in rows.fetchall():
            gym = json.loads(row[0])
            gyms.append(gym)
    
    return gyms


def get_gym_by_ref_id(ref_id):
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    count = 0
    rows = cursor.execute(
        '''select jsondata  from gyms where lower(trim(json_extract(jsondata, '$.ref_id'))) like lower(trim(?));''', [ref_id])

    one = rows.fetchone()
    db.close()
    if one is not None and one[0] is not None:
        return json.loads(one[0])


    return None


def get_all_gym_names():
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    gym_names = []

    try:
        rows = cursor.execute(
            '''SELECT json_extract(jsondata, '$.name') FROM gyms'''
        )

        gym_names = [row[0] for row in rows.fetchall() if row[0] is not None]
    except Exception as e:
        logging.error(f"Error retrieving gym names: {e}")
    finally:
        db.close()

    return gym_names




def get_all_routes_ids():
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    count = 0
    rows = cursor.execute(
        '''SELECT id, gym_id FROM ''' + ROUTES_TABLE + '''  ;''')

    routes = []
    if rows is not None and rows.arraysize > 0:
        for row in rows.fetchall():
            #comp = row[0]
            #routes = json.loads(row[0])

            routes.append({'id':row[0],'gym_id':row[1]})
            #gyms[gym['id']] = gym

    db.close()
    return routes


def get_routes_by_id(routesid):
    routes = _get_routes(routesid)
    return routes


def _get_routes(routesid):
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    count = 0
    one = cursor.execute(
        '''SELECT jsondata, gym_id FROM ''' + ROUTES_TABLE + ''' where id=? LIMIT 1;''', [routesid])
    one = one.fetchone()
    db.close()

    if one is None or one[0] is None:
        return None

    routes = json.loads(one[0])
    routes['gym_id'] = one[1]
    return routes


def _add_gym(gymid, routesid, gym):
    db = lite.connect(COMPETITIONS_DB)

    db.in_transaction
    cursor = db.cursor()
    jsondata = json.dumps(gym)
    cursor.execute("INSERT INTO " + GYM_TABLE + " (id, routesid, jsondata, added_at ) "
                                                   "values ( ?, ?, ?, datetime('now'))",
                   [str(gymid), str(routesid),  jsondata])

    logging.info('added gym: '+str(jsondata))

    db.commit()
    db.close()


def delete_routes(routesid):
    if routesid is None:
        return
    db = lite.connect(COMPETITIONS_DB)

    db.in_transaction
    cursor = db.cursor()
    cursor.execute("delete from " + ROUTES_TABLE + " where id=?",
                   [str(routesid)])

    logging.info('deleted routes: '+str(routesid))

    db.commit()
    db.close()


def _delete_routes_by_gymid(gymid):
    if gymid is None:
        return
    db = lite.connect(COMPETITIONS_DB)

    db.in_transaction
    cursor = db.cursor()
    cursor.execute("delete from " + ROUTES_TABLE + " where gym_id=?",
                   [str(gymid)])

    logging.info('deleted routes for gym: '+str(gymid))

    db.commit()
    db.close()


def _delete_gym(gymid):
    if gymid is None:
        return
    db = lite.connect(COMPETITIONS_DB)

    db.in_transaction
    cursor = db.cursor()
    cursor.execute("delete from " + GYM_TABLE + " where id=?",
                   [str(gymid)])

    logging.info('deleted gym: '+str(gymid))

    db.commit()
    db.close()


def _update_gym_routes(gymid, routesid, jsondata):
    db = lite.connect(COMPETITIONS_DB)

    #db.in_transaction
    cursor = db.cursor()

    cursor.execute("update " + GYM_TABLE + " set  routesid = ? , jsondata = ? , added_at=datetime('now' ) where id=?",
                   [ str(routesid), json.dumps(jsondata), str(gymid)])

    logging.info('updated gym with routes: '+str(routesid))

    db.commit()
    db.close()


def _update_gym(gymid, jsondata):
    db = lite.connect(COMPETITIONS_DB)

    #db.in_transaction
    cursor = db.cursor()

    cursor.execute("update " + GYM_TABLE + " set jsondata = ?  where id=?",
                   [json.dumps(jsondata), str(gymid)])

    logging.info('updated gym: '+jsondata['name'])

    db.commit()
    db.close()


def _add_routes(routesid, gym_id, jsondata):
    db = lite.connect(COMPETITIONS_DB)

    #db.in_transaction
    cursor = db.cursor()

    cursor.execute("INSERT INTO " + ROUTES_TABLE + " (id, gym_id, jsondata, added_at ) "
                                                   "values (?, ?, ?, datetime('now'))",
                   [str(routesid), str(gym_id), json.dumps(jsondata)])

    logging.info('added routes: '+str(jsondata))
    db.commit()
    db.close()


def _update_routes(routesid, jsondata):
    db = lite.connect(COMPETITIONS_DB)

    #db.in_transaction
    cursor = db.cursor()
    cursor.execute("BEGIN")
    cursor.execute("Update " + ROUTES_TABLE + " set  jsondata = ? where id = ?  ",
                                                   [json.dumps(jsondata), str(routesid)])

    logging.info('updated route: '+str(routesid))
    db.commit()
    db.close()


def save_image(img_id, logourl):
    logourl_response = requests.get(logourl)

    picture = lite.Binary(logourl_response.content)
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()

    cursor.execute('''INSERT INTO ''' +IMG_TABLE+'''  (id, picture, source) VALUES (?, ?, ?)''',
                   [img_id, picture, logourl])
    db.commit()
    db.close()


def get_image(img_id):
# This can only serve one image at a time, so match by id
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    cursor.execute("select picture from " +IMG_TABLE+" WHERE id = ?", (img_id,))
    result = cursor.fetchone()
    image_bytes = result[0]

    bytes_io = BytesIO(image_bytes)
    return bytes_io



#####################################
# migration and one time use methods

# sample query to get non confirmed users
# select email  from climbers  where lower(trim(json_extract(jsondata, '$.is_confirmed'))) like '0' ;
def update_gym_data(reference_data):
    logging.info("-----  updating gym data -----")    

    # Retrieve all gyms from the GYM_TABLE
    conn = lite.connect(COMPETITIONS_DB)
    cursor = conn.cursor()
    
    cursor.execute('''SELECT id, jsondata FROM ''' + GYM_TABLE + ''' ;''')
    gyms = cursor.fetchall()

    for gym in gyms:
        gym_id, jsondata = gym
        gym_data = json.loads(jsondata)

        if 'added_by' in gym_data:
            email = gym_data['added_by']

            # Retrieve the user ID corresponding to the email address
            cursor.execute('''SELECT id FROM ''' + USERS_TABLE + ''' WHERE email = ?''', (email,))
            user = cursor.fetchone()

            if user is not None:
                user_id = user[0]

                # Update the added_by field with the user ID
                gym_data['added_by'] = user_id

                # Convert the updated gym data back to JSON
                updated_jsondata = json.dumps(gym_data)

                # Update the jsondata field in the GYM_TABLE
                cursor.execute('''UPDATE ''' + GYM_TABLE + ''' SET jsondata = ? WHERE id = ?''', (updated_jsondata, gym_id))

        if 'status' not in gym_data or gym_data.get('status') is None:
            gym_data['status'] = reference_data.get('gym_status').get('confirmed')

            # Convert the updated gym data back to JSON
            updated_jsondata = json.dumps(gym_data)

            # Update the jsondata field in the GYM_TABLE
            cursor.execute('''UPDATE ''' + GYM_TABLE + ''' SET jsondata = ? WHERE id = ?''', (updated_jsondata, gym_id))

        if 'organization' not in gym_data or gym_data.get('organization') is None:
            gym_data['organization'] = 'FSGT'

            # Convert the updated gym data back to JSON
            updated_jsondata = json.dumps(gym_data)

            # Update the jsondata field in the GYM_TABLE
            cursor.execute('''UPDATE ''' + GYM_TABLE + ''' SET jsondata = ? WHERE id = ?''', (updated_jsondata, gym_id))

    cursor.execute('''SELECT id, jsondata FROM ''' + ROUTES_TABLE + ''' ;''')
    routesSets = cursor.fetchall()
    
    # set grades to lowercase
    for routeSet in routesSets:
        route_id = routeSet[0]
        jsondata = json.loads(routeSet[1])

        # Modify the jsondata as needed
        # Example: Add a new key-value pair
        routes = jsondata.get('routes')
        modified = False
        if routes is not None:
            for route in routes:
                grade = route.get('grade')
                if grade and any(char.isupper() for char in grade):
                    route['grade'] = grade.lower()
                    modified = True


        # Convert the jsondata back to a JSON string
        if modified:
            updated_jsondata = json.dumps(jsondata)
            cursor.execute('''UPDATE ''' + ROUTES_TABLE + ''' SET jsondata = ? WHERE id = ?''', (updated_jsondata, route_id))




    # Commit the changes and close the connection
    conn.commit()
    conn.close()


def update_users_data():
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    
    # Fetch all users
    cursor.execute(f'SELECT id, jsondata FROM {USERS_TABLE}')
    users = cursor.fetchall()
    
    for user_id, jsondata in users:
        user = json.loads(jsondata)
        
        # Check if any of the specified fields are not empty
        if user.get('fpictureurl') or user.get('gpictureurl') or user.get('fname') or user.get('fid') or user.get('gname'):
            user['is_confirmed'] = True
            
            # Update the user data in the database
            updated_jsondata = json.dumps(user)
            cursor.execute(f'UPDATE {USERS_TABLE} SET jsondata = ? WHERE id = ?', (updated_jsondata, user_id))
            
            # Update the user data in the database
            #updated_jsondata = json.dumps(user)
            #cursor.execute(f'UPDATE {USERS_TABLE} SET jsondata = ? WHERE id = ?', (updated_jsondata, user_id))
    # Commit the changes
    db.commit()
    db.close()


def _parse_date(date_str):
    formats = ["%Y-%m-%d", "%d-%m-%Y"]
    for fmt in formats:
        try:
            parsed_date = datetime.strptime(date_str, fmt)
            formatted_date = parsed_date.strftime("%m-%d-%Y")
            return True, formatted_date
        except ValueError:
            continue
    return False, date_str


# competitions migration function
# re-syncs the query columns from jsondata for every competition
def update_competitions_data():
    db = lite.connect(COMPETITIONS_DB)
    cursor = db.cursor()
    
    cursor.execute(f'SELECT id, jsondata FROM {COMPETITIONS_TABLE}')
    competitions = cursor.fetchall()
    assignments = ", ".join(column + "=?" for column in COMPETITION_COLUMNS)
    for competition_id, jsondata in competitions:
        competition = json.loads(jsondata)
        cursor.execute(f'UPDATE {COMPETITIONS_TABLE} SET {assignments} WHERE id=?',
                       _competition_column_values(competition) + [competition_id])

    db.commit()
    db.close()

if __name__ == '__main__':
    init()
    #library = loadLibraryFromFiles()
    #getOrphanedTracks(library)



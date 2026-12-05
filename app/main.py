import sys

from dataclasses import dataclass

# import sqlparse - available if you need it!


def read_varint(data, offset):
    value = 0
    for index in range(9):
        byte = data[offset + index]
        if index == 8:
            return (value << 8) | byte, offset + 9
        value = (value << 7) | (byte & 0x7F)
        if byte < 0x80:
            return value, offset + index + 1


def serial_type_length(serial_type):
    if serial_type in (0, 8, 9, 10, 11):
        return 0
    if serial_type <= 4:
        return serial_type
    if serial_type == 5:
        return 6
    if serial_type in (6, 7):
        return 8
    return (serial_type - 12) // 2


def read_table_leaf_pages(database_file, root_page, page_size):
    pages_to_visit = [root_page]
    while pages_to_visit:
        page_number = pages_to_visit.pop()
        database_file.seek((page_number - 1) * page_size)
        page = database_file.read(page_size)
        if page[0] == 5:
            cell_count = int.from_bytes(page[3:5], byteorder="big")
            pages_to_visit.append(int.from_bytes(page[8:12], byteorder="big"))
            for index in range(cell_count):
                cell_offset = int.from_bytes(page[12 + index * 2:14 + index * 2], byteorder="big")
                pages_to_visit.append(int.from_bytes(page[cell_offset:cell_offset + 4], byteorder="big"))
        else:
            yield page


def read_record(data, offset):
    header_size, header_cursor = read_varint(data, offset)
    body_offset = offset + header_size
    serial_types = []
    while header_cursor < body_offset:
        serial_type, header_cursor = read_varint(data, header_cursor)
        serial_types.append(serial_type)
    return serial_types, body_offset


def read_index_entry(page, cell_offset, interior):
    child_page = int.from_bytes(page[cell_offset:cell_offset + 4], byteorder="big") if interior else None
    cursor = cell_offset + 4 if interior else cell_offset
    _, cursor = read_varint(page, cursor)
    serial_types, body_offset = read_record(page, cursor)
    country_length = serial_type_length(serial_types[0])
    country = page[body_offset:body_offset + country_length].decode("utf-8")
    rowid_type = serial_types[-1]
    rowid_offset = body_offset + sum(serial_type_length(value) for value in serial_types[:-1])
    rowid_length = serial_type_length(rowid_type)
    if rowid_type in (8, 9):
        rowid = rowid_type - 8
    else:
        rowid = int.from_bytes(
            page[rowid_offset:rowid_offset + rowid_length],
            byteorder="big",
            signed=True,
        )
    return child_page, country, rowid


def find_index_rowids(database_file, root_page, page_size, value):
    pages_to_visit = [root_page]
    rowids = []
    while pages_to_visit:
        page_number = pages_to_visit.pop()
        database_file.seek((page_number - 1) * page_size)
        page = database_file.read(page_size)
        cell_count = int.from_bytes(page[3:5], byteorder="big")
        if page[0] == 2:
            entries = []
            for index in range(cell_count):
                cell_offset = int.from_bytes(page[12 + index * 2:14 + index * 2], byteorder="big")
                entries.append(read_index_entry(page, cell_offset, True))
            lower = 0
            while lower < cell_count and entries[lower][1] < value:
                lower += 1
            upper = lower
            while upper < cell_count and entries[upper][1] == value:
                rowids.append(entries[upper][2])
                upper += 1
            children = [entry[0] for entry in entries]
            children.append(int.from_bytes(page[8:12], byteorder="big"))
            pages_to_visit.extend(children[lower:upper + 1])
        else:
            for index in range(cell_count):
                cell_offset = int.from_bytes(page[8 + index * 2:10 + index * 2], byteorder="big")
                _, country, rowid = read_index_entry(page, cell_offset, False)
                if country == value:
                    rowids.append(rowid)
                elif country > value:
                    break
    return rowids


def find_table_record(database_file, root_page, page_size, target_rowid):
    page_number = root_page
    while True:
        database_file.seek((page_number - 1) * page_size)
        page = database_file.read(page_size)
        cell_count = int.from_bytes(page[3:5], byteorder="big")
        if page[0] == 5:
            child_page = int.from_bytes(page[8:12], byteorder="big")
            for index in range(cell_count):
                cell_offset = int.from_bytes(page[12 + index * 2:14 + index * 2], byteorder="big")
                key = read_varint(page, cell_offset + 4)[0]
                if target_rowid <= key:
                    child_page = int.from_bytes(page[cell_offset:cell_offset + 4], byteorder="big")
                    break
            page_number = child_page
        else:
            for index in range(cell_count):
                cell_offset = int.from_bytes(page[8 + index * 2:10 + index * 2], byteorder="big")
                _, cursor = read_varint(page, cell_offset)
                rowid, cursor = read_varint(page, cursor)
                if rowid == target_rowid:
                    serial_types, body_offset = read_record(page, cursor)
                    return page, serial_types, body_offset
            return None


database_file_path = sys.argv[1]
command = sys.argv[2]

if command == ".dbinfo":
    with open(database_file_path, "rb") as database_file:
        # You can use print statements as follows for debugging, they'll be visible when running tests.
        print("Logs from your program will appear here!", file=sys.stderr)

        # TODO: Uncomment the code below to pass the first stage
        database_file.seek(16)  # Skip the first 16 bytes of the header
        page_size = int.from_bytes(database_file.read(2), byteorder="big")
        print(f"database page size: {page_size}")
        database_file.seek(103)
        table_count = int.from_bytes(database_file.read(2), byteorder="big")
        print(f"number of tables: {table_count}")
elif command == ".tables":
    with open(database_file_path, "rb") as database_file:
        database_file.seek(16)
        page_size = int.from_bytes(database_file.read(2), byteorder="big")
        database_file.seek(0)
        page = database_file.read(page_size)
        cell_count = int.from_bytes(page[103:105], byteorder="big")
        table_names = []

        for index in range(cell_count):
            cell_offset = int.from_bytes(page[108 + index * 2:110 + index * 2], byteorder="big")
            _, cursor = read_varint(page, cell_offset)
            _, cursor = read_varint(page, cursor)
            header_size, header_cursor = read_varint(page, cursor)
            type_serial, header_cursor = read_varint(page, header_cursor)
            name_serial, header_cursor = read_varint(page, header_cursor)
            table_serial, _ = read_varint(page, header_cursor)

            body_offset = cursor + header_size
            table_offset = body_offset + (type_serial - 13) // 2 + (name_serial - 13) // 2
            table_length = (table_serial - 13) // 2
            table_name = page[table_offset:table_offset + table_length].decode("utf-8")
            if not table_name.startswith("sqlite_"):
                table_names.append(table_name)

        print(" ".join(table_names))
elif command.lower().startswith("select "):
    query_parts = command.split()
    from_index = next(index for index, part in enumerate(query_parts) if part.lower() == "from")
    where_index = next((index for index, part in enumerate(query_parts) if part.lower() == "where"), len(query_parts))
    table_name = query_parts[from_index + 1]
    selected_columns = [column.strip() for column in " ".join(query_parts[1:from_index]).split(",")]
    where_column = query_parts[where_index + 1] if where_index < len(query_parts) else None
    where_value = " ".join(query_parts[where_index + 3:]).strip("'\"") if where_column else None
    is_count = len(selected_columns) == 1 and selected_columns[0].lower() == "count(*)"
    with open(database_file_path, "rb") as database_file:
        database_file.seek(16)
        page_size = int.from_bytes(database_file.read(2), byteorder="big")
        database_file.seek(0)
        schema_page = database_file.read(page_size)
        cell_count = int.from_bytes(schema_page[103:105], byteorder="big")
        root_page = 0
        index_root_page = 0

        for index in range(cell_count):
            cell_offset = int.from_bytes(schema_page[108 + index * 2:110 + index * 2], byteorder="big")
            _, cursor = read_varint(schema_page, cell_offset)
            _, cursor = read_varint(schema_page, cursor)
            header_size, header_cursor = read_varint(schema_page, cursor)
            serial_types = []
            while header_cursor < cursor + header_size:
                serial_type, header_cursor = read_varint(schema_page, header_cursor)
                serial_types.append(serial_type)

            body_offset = cursor + header_size
            schema_type_length = serial_type_length(serial_types[0])
            schema_type = schema_page[body_offset:body_offset + schema_type_length].decode("utf-8")
            schema_name_offset = body_offset + schema_type_length
            schema_name_length = serial_type_length(serial_types[1])
            schema_name = schema_page[schema_name_offset:schema_name_offset + schema_name_length].decode("utf-8")
            name_offset = body_offset + sum((serial_type - 13) // 2 for serial_type in serial_types[:2])
            name_length = serial_type_length(serial_types[2])
            schema_table_name = schema_page[name_offset:name_offset + name_length].decode("utf-8")
            if schema_table_name == table_name:
                rootpage_offset = name_offset + name_length
                rootpage_length = {1: 1, 2: 2, 3: 3, 4: 4, 5: 6, 6: 8}[serial_types[3]]
                schema_root_page = int.from_bytes(
                    schema_page[rootpage_offset:rootpage_offset + rootpage_length],
                    byteorder="big",
                    signed=True,
                )
                if schema_type == "table" and schema_name == table_name:
                    root_page = schema_root_page
                elif schema_type == "index" and schema_name == f"idx_{table_name}_{where_column}":
                    index_root_page = schema_root_page
                if schema_type == "table" and schema_name == table_name and not is_count:
                    sql_offset = rootpage_offset + rootpage_length
                    sql_length = (serial_types[4] - 13) // 2
                    create_statement = schema_page[sql_offset:sql_offset + sql_length].decode("utf-8")
                    definitions = create_statement[create_statement.index("(") + 1:create_statement.rindex(")")].split(",")
                    stored_columns = []
                    rowid_columns = set()
                    for definition in definitions:
                        column_parts = definition.strip().split()
                        if not column_parts or column_parts[0].upper() in {"PRIMARY", "UNIQUE", "CHECK", "FOREIGN", "CONSTRAINT"}:
                            continue
                        column_name = column_parts[0].strip('"`[]')
                        stored_columns.append(column_name)
                        if (
                            len(column_parts) >= 4
                            and column_parts[1].upper() == "INTEGER"
                            and column_parts[2].upper() == "PRIMARY"
                            and column_parts[3].upper() == "KEY"
                        ):
                            rowid_columns.add(column_name)
                    column_indices = [None if column in rowid_columns else stored_columns.index(column) for column in selected_columns]
                    where_column_index = stored_columns.index(where_column) if where_column else None
                    where_uses_rowid = where_column in rowid_columns if where_column else False

        if index_root_page and where_column:
            matching_rowids = find_index_rowids(database_file, index_root_page, page_size, where_value)
            if is_count:
                print(len(matching_rowids))
            else:
                for rowid in matching_rowids:
                    record = find_table_record(database_file, root_page, page_size, rowid)
                    if record is None:
                        continue
                    table_page, serial_types, body_offset = record
                    values = []
                    for column_index in column_indices:
                        if column_index is None:
                            values.append(str(rowid))
                            continue
                        value_offset = body_offset + sum(
                            serial_type_length(serial_type) for serial_type in serial_types[:column_index]
                        )
                        value_length = serial_type_length(serial_types[column_index])
                        values.append(table_page[value_offset:value_offset + value_length].decode("utf-8"))
                    print("|".join(values))
        else:
            total_cell_count = 0
            for table_page in read_table_leaf_pages(database_file, root_page, page_size):
                cell_count = int.from_bytes(table_page[3:5], byteorder="big")
                total_cell_count += cell_count
                if is_count:
                    continue
                for index in range(cell_count):
                    cell_offset = int.from_bytes(table_page[8 + index * 2:10 + index * 2], byteorder="big")
                    _, cursor = read_varint(table_page, cell_offset)
                    rowid, cursor = read_varint(table_page, cursor)
                    header_size, header_cursor = read_varint(table_page, cursor)
                    body_offset = cursor + header_size
                    serial_types = []
                    while header_cursor < body_offset:
                        serial_type, header_cursor = read_varint(table_page, header_cursor)
                        serial_types.append(serial_type)
                    if where_uses_rowid:
                        if str(rowid) != where_value:
                            continue
                    elif where_column_index is not None:
                        value_offset = body_offset + sum(
                            serial_type_length(serial_type) for serial_type in serial_types[:where_column_index]
                        )
                        value_length = serial_type_length(serial_types[where_column_index])
                        value = table_page[value_offset:value_offset + value_length].decode("utf-8")
                        if value != where_value:
                            continue
                    values = []
                    for column_index in column_indices:
                        if column_index is None:
                            values.append(str(rowid))
                            continue
                        value_offset = body_offset + sum(
                            serial_type_length(serial_type) for serial_type in serial_types[:column_index]
                        )
                        value_length = serial_type_length(serial_types[column_index])
                        values.append(table_page[value_offset:value_offset + value_length].decode("utf-8"))
                    print("|".join(values))
            if is_count:
                print(total_cell_count)
else:
    print(f"Invalid command: {command}")

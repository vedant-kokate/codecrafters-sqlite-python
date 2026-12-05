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
else:
    print(f"Invalid command: {command}")
